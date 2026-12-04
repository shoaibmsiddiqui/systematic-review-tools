let SETTINGS = { proxy1: "", proxy2: "" /*, scihub: "https://sci-hub.ru/" */ };
let scannedStudies = [];
let uploadedFiles = [];

function on(id, event, handler) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, handler);
  else console.warn(`Missing element #${id} — make sure popup.html is up to date.`);
}

function setStatus(id, msg, isError = false) {
  const el = document.getElementById(id);
  if (!el) return;
  el.style.color = isError ? "#d32f2f" : "#555";
  el.innerText = msg;
}

document.addEventListener('DOMContentLoaded', async () => {
  try {
    if (browser?.storage?.local) {
      const data = await browser.storage.local.get({
        proxy1: "https://proxy.lib.umich.edu/login?url=",
        proxy2: "https://login.lecomlrc.lecom.edu/login?url="
        /*, scihub: "https://sci-hub.ru/" */
      });
      SETTINGS = data;
    } else {
      console.warn("browser.storage.local unavailable — check 'storage' permission in manifest.json.");
    }

    const p1 = document.getElementById('proxy1Input');
    const p2 = document.getElementById('proxy2Input');
    /*
    const sh = document.getElementById('scihubInput');
    if (sh) sh.value = SETTINGS.scihub;
    */
    if (p1) p1.value = SETTINGS.proxy1;
    if (p2) p2.value = SETTINGS.proxy2;
  } catch (err) {
    console.error("Init error:", err);
    setStatus('copyStatus', `Init error: ${err.message}`, true);
  }
});

['Copy', 'Find', 'Uploaded', 'Settings'].forEach(tab => {
  on(`tab${tab}`, 'click', () => {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    document.getElementById(`tab${tab}`)?.classList.add('active');
    document.getElementById(`view${tab}`)?.classList.add('active');
  });
});

// ==========================================
// MODULE 1: COPY ABSTRACTS
// ==========================================
on('copyBtn', 'click', async () => {
  setStatus('copyStatus', "Extracting... please wait.");
  try {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    const results = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractAbstracts
    });
    const data = results?.[0]?.result;
    if (data && data.text) {
      await navigator.clipboard.writeText(data.text);
      setStatus('copyStatus', `Successfully copied ${data.count} abstracts!`);
    } else {
      setStatus('copyStatus', "No abstracts found on this page.");
    }
  } catch (err) {
    console.error("Copy error:", err);
    setStatus('copyStatus', `Error: ${err.message}`, true);
  }
});

async function extractAbstracts() {
  const closedBtns = document.querySelectorAll('button[data-pendo-key="show-abstract-button"]');
  closedBtns.forEach(btn => btn.click());
  if (closedBtns.length > 0) await new Promise(r => setTimeout(r, 600));

  const studies = document.querySelectorAll('div[data-testclass="study"]');
  let output = "";
  studies.forEach(study => {
    let idAuthorYear = "";
    for (let p of study.querySelectorAll('p')) {
      if (p.textContent.trim().startsWith('#')) { idAuthorYear = p.textContent.trim(); break; }
    }
    const titleEl = study.querySelector('h3.webpack-pages-StudyList-StudyListItem-StudyReference-module__title, h3.webpack-components-core-Typography-components-Heading-Heading-module__heading');
    const abstractEl = study.querySelector('p.webpack-pages-StudyList-StudyListItem-ReferenceActions-module__abstract, p[class*="abstract"]');
    output += `${idAuthorYear}\nTitle: ${titleEl ? titleEl.textContent.trim() : "N/A"}\nAbstract: ${abstractEl ? abstractEl.textContent.trim() : "N/A"}\n\n-----------------------------------\n\n`;
  });
  return { text: output, count: studies.length };
}

// ==========================================
// MODULE 2: FULL TEXT FINDER & UPLOADER
// ==========================================
on('scanBtn', 'click', async () => {
  setStatus('findStatus', "Scraping citations from Covidence...");
  try {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    const injection = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      func: scrapeCovidenceStudies
    });

    const scraped = injection?.[0]?.result;
    if (!scraped || scraped.length === 0) {
      setStatus('findStatus', "No studies found on this page.");
      return;
    }

    scannedStudies = scraped;
    setStatus('findStatus', `Executing waterfall for ${scannedStudies.length} papers...`);
    await resolveFullTexts(scannedStudies);
    renderResults();
  } catch (err) {
    console.error("Scan error:", err);
    setStatus('findStatus', `Error: ${err.message}`, true);
  }
});

function scrapeCovidenceStudies() {
  const results = [];
  document.querySelectorAll('div[data-testclass="study"]').forEach(card => {
    let idAuthorYear = "";
    for (let p of card.querySelectorAll('p')) {
      if (p.textContent.trim().startsWith('#')) { idAuthorYear = p.textContent.trim(); break; }
    }
    const titleEl = card.querySelector('h3.webpack-pages-StudyList-StudyListItem-StudyReference-module__title, h3.webpack-components-core-Typography-components-Heading-Heading-module__heading');

    let doi = "";
    const doiMatch = card.textContent.match(/10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+/);
    if (doiMatch) doi = doiMatch[0].replace(/[.,;:]$/, '');

    const libkeyEl = card.querySelector('a[data-pendo-key="libkey-link"]');
    results.push({
      testId: card.getAttribute('data-testid') || "",
      idAuthorYear,
      title: titleEl ? titleEl.textContent.trim() : "",
      doi,
      libkeyUrl: libkeyEl ? libkeyEl.href : "",
      alreadyUploaded: !!card.querySelector('a[data-pendo-key="reference-pdf-link"], button[data-pendo-key="show-full-text-button"], button[data-pendo-key="hide-full-text-button"]')
    });
  });
  return results;
}

async function resolveFullTexts(studies) {
  for (let study of studies) {
    if (study.alreadyUploaded) { study.status = "uploaded"; continue; }
    study.pdfUrl = null; study.source = null; study.status = "maybe";

    if (study.libkeyUrl) {
      study.pdfUrl = study.libkeyUrl; study.source = "LibKey"; study.status = "ready"; continue;
    }
    if (!study.doi) continue;

    try {
      const unpRes = await fetch(`https://api.unpaywall.org/v2/${encodeURIComponent(study.doi)}?email=researcher@covidence-assistant.com`);
      if (unpRes.ok) {
        const unpData = await unpRes.json();
        if (unpData.is_oa && unpData.best_oa_location?.url_for_pdf) {
          study.pdfUrl = unpData.best_oa_location.url_for_pdf; study.source = "Unpaywall"; study.status = "ready"; continue;
        }
      }
    } catch (e) { }

    try {
      const dissRes = await fetch(`https://dissem.in/api/${encodeURIComponent(study.doi)}`);
      if (dissRes.ok) {
        const dissData = await dissRes.json();
        if (dissData.paper?.pdf_url) {
          study.pdfUrl = dissData.paper.pdf_url; study.source = "Dissemin"; study.status = "ready"; continue;
        }
      }
    } catch (e) { }

    try {
      const epmcRes = await fetch(`https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:${encodeURIComponent(study.doi)}&resultType=core&format=json`);
      if (epmcRes.ok) {
        const epmcData = await epmcRes.json();
        const doc = epmcData.resultList?.result?.[0];
        const pdfObj = doc?.isOpenAccess === 'Y'
          ? doc.fullTextUrlList?.fullTextUrl?.find(u => u.documentStyle?.toUpperCase() === 'PDF')
          : null;
        if (pdfObj) {
          study.pdfUrl = pdfObj.url; study.source = "EuropePMC"; study.status = "ready"; continue;
        }
      }
    } catch (e) { }

    const proxies = [
      { name: "Proxy 1", prefix: SETTINGS.proxy1 },
      { name: "Proxy 2", prefix: SETTINGS.proxy2 }
    ];

    let proxyFound = false;
    for (let proxy of proxies) {
      if (!proxy.prefix) continue;
      try {
        const proxyUrl = `${proxy.prefix}https://doi.org/${study.doi}`;
        const res = await fetch(proxyUrl, { credentials: 'include' });
        const text = await res.text();
        const doc = new DOMParser().parseFromString(text, 'text/html');
        const pdfMeta = doc.querySelector('meta[name="citation_pdf_url"]');
        if (pdfMeta?.content) {
          study.pdfUrl = pdfMeta.content;
          study.source = proxy.name;
          study.status = "ready";
          proxyFound = true;
          break;
        }
      } catch (e) { }
    }
    if (proxyFound) continue;

    /*
    Temporarily disabled. Keep this resolver inactive pending a review of access rights
    and the legal requirements that apply to its use.
    if (SETTINGS.scihub) {
      try {
        const scihubUrl = `${SETTINGS.scihub}${study.doi}`;
        const res = await fetch(scihubUrl, { credentials: 'omit' });
        const text = await res.text();
        const doc = new DOMParser().parseFromString(text, 'text/html');
        const embed = doc.querySelector('embed[type="application/pdf"], iframe#pdf');
        let pdfSrc = embed ? embed.getAttribute('src') : null;
        if (!pdfSrc) {
          const fallbackMatch = text.match(/location\.href='([^']+)'/);
          if (fallbackMatch) pdfSrc = fallbackMatch[1];
        }
        if (pdfSrc) {
          study.pdfUrl = pdfSrc.startsWith('//')
            ? 'https:' + pdfSrc
            : (pdfSrc.startsWith('/') ? new URL(scihubUrl).origin + pdfSrc : pdfSrc);
          study.source = "Sci-Hub";
          study.status = "ready";
        }
      } catch (e) { }
    }
    */
  }
}

function renderResults() {
  const readyList = document.getElementById('readyList');
  const maybeList = document.getElementById('maybeList');
  if (!readyList || !maybeList) return;
  readyList.innerHTML = "";
  maybeList.innerHTML = "";

  const readyItems = scannedStudies.filter(s => s.status === "ready");
  const maybeItems = scannedStudies.filter(s => s.status === "maybe");

  document.getElementById('readyCount').innerText = readyItems.length;
  document.getElementById('maybeCount').innerText = maybeItems.length;

  readyItems.forEach((study, idx) => {
    const div = document.createElement('div');
    div.className = "item";
    div.innerHTML = `
      <div class="item-header"><span>${escapeHtml(study.idAuthorYear)}</span> <span class="tag-found">${escapeHtml(study.source)}</span></div>
      <div class="item-meta"><strong>Title:</strong> ${escapeHtml(study.title)}</div>
      <div class="item-actions" id="action-area-${idx}">
        <a href="${escapeHtml(study.pdfUrl)}" target="_blank">Preview PDF</a>
        <label style="margin-left: auto;">
          <input type="checkbox" class="upload-select" data-index="${idx}" checked> Upload
        </label>
      </div>
    `;
    readyList.appendChild(div);
  });

  maybeItems.forEach(study => {
    const div = document.createElement('div');
    div.className = "item";
    const doiUrl = study.doi ? `https://doi.org/${study.doi}` : null;

    let linksHTML = study.doi ? `<a href="https://scholar.google.com/scholar?q=${encodeURIComponent(study.doi)}" target="_blank">Google Scholar</a>` : '';
    if (study.doi) {
      if (SETTINGS.proxy1) linksHTML += `<a href="${escapeHtml(SETTINGS.proxy1 + doiUrl)}" target="_blank">Proxy 1</a>`;
      if (SETTINGS.proxy2) linksHTML += `<a href="${escapeHtml(SETTINGS.proxy2 + doiUrl)}" target="_blank">Proxy 2</a>`;
      /*
      if (SETTINGS.scihub) linksHTML += `<a href="${escapeHtml(SETTINGS.scihub + study.doi)}" target="_blank">Sci-Hub</a>`;
      */
    }

    div.innerHTML = `
      <div class="item-header"><span>${escapeHtml(study.idAuthorYear)}</span> <span class="tag-maybe">Not Found - Manual Check</span></div>
      <div class="item-meta">${escapeHtml(study.title)}</div>
      <div class="item-actions">${linksHTML}</div>
    `;
    maybeList.appendChild(div);
  });

  document.getElementById('resultsArea').style.display = "block";
  document.getElementById('uploadAllBtn').style.display = readyItems.length > 0 ? "inline-block" : "none";
  setStatus('findStatus', "Resolution complete.");
}

on('uploadAllBtn', 'click', async () => {
  const checkboxes = document.querySelectorAll('.upload-select:checked');
  const readyItems = scannedStudies.filter(s => s.status === "ready");
  setStatus('findStatus', "Processing individual uploads...");

  try {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });

    for (let cb of checkboxes) {
      const item = readyItems[parseInt(cb.dataset.index, 10)];
      const cleanName = item.idAuthorYear.replace(/[^a-zA-Z0-9_]/g, "_").replace(/_+/g, "_").replace(/^_|_$/g, "");
      const actionArea = document.getElementById(`action-area-${cb.dataset.index}`);

      actionArea.innerHTML = `<span style="color:#0070f3; font-weight:bold; font-size:11px;">Fetching PDF...</span>`;

      try {
        const response = await fetch(item.pdfUrl);
        const contentType = response.headers.get("content-type") || "";

        if (contentType.toLowerCase().includes("text/html")) {
          actionArea.innerHTML = `<span style="color:#d32f2f; font-weight:bold; font-size:11px;">Blocked by HTML wall (Click Preview)</span>`;
          continue;
        }

        const blob = await response.blob();
        const base64Data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onloadend = () => resolve(reader.result.split(',')[1]);
          reader.onerror = reject;
          reader.readAsDataURL(blob);
        });

        actionArea.innerHTML = `<span style="color:#0070f3; font-weight:bold; font-size:11px;">Injecting into Covidence...</span>`;

        const injection = await browser.scripting.executeScript({
          target: { tabId: tab.id },
          func: dispatchUploadToCovidence,
          args: [item.idAuthorYear, base64Data, `${cleanName}.pdf`]
        });

        const result = injection?.[0]?.result;
        if (result?.success) {
          actionArea.innerHTML = `<span style="color:#28a745; font-weight:bold; font-size:11px;">Uploaded Successfully ✓</span>`;
        } else {
          actionArea.innerHTML = `<span style="color:#d32f2f; font-weight:bold; font-size:11px;">Failed: ${escapeHtml(result?.error || 'Unknown UI Error')}</span>`;
        }
      } catch (e) {
        actionArea.innerHTML = `<span style="color:#d32f2f; font-weight:bold; font-size:11px;">Network/CORS Error (Click Preview)</span>`;
      }
    }

    setStatus('findStatus', "Finished processing uploads.");
  } catch (err) {
    console.error("Upload batch error:", err);
    setStatus('findStatus', `Error: ${err.message}`, true);
  }
});

async function dispatchUploadToCovidence(idAuthorYear, base64Data, fileName) {
  const cards = Array.from(document.querySelectorAll('div[data-testclass="study"]'));
  const card = cards.find(c => Array.from(c.querySelectorAll('p')).some(p => p.textContent.trim().startsWith(idAuthorYear)));
  if (!card) return { success: false, error: "Card not found on page" };

  const uploadBtn = card.querySelector('button[data-pendo-key="upload-full-text-button"], a[data-pendo-key="upload-full-text-button"], button[data-pendo-key="manage-full-text-button"]');
  if (!uploadBtn) return { success: false, error: "Upload button missing" };

  uploadBtn.click();
  await new Promise(r => setTimeout(r, 1000));

  const fileInput = document.querySelector('input[type="file"]');
  if (!fileInput) {
    document.querySelector('button[aria-label="Close"]')?.click();
    return { success: false, error: "File input not found in modal" };
  }

  const byteString = atob(base64Data);
  const ab = new ArrayBuffer(byteString.length);
  const ia = new Uint8Array(ab);
  for (let i = 0; i < byteString.length; i++) ia[i] = byteString.charCodeAt(i);
  const file = new File([ab], fileName, { type: "application/pdf" });

  const dataTransfer = new DataTransfer();
  dataTransfer.items.add(file);

  const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "files").set;
  nativeSetter.call(fileInput, dataTransfer.files);
  fileInput.dispatchEvent(new Event('change', { bubbles: true }));

  let uploaded = false;
  for (let i = 0; i < 40; i++) {
    await new Promise(r => setTimeout(r, 500));
    const doneBtn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Done');
    if (doneBtn && !doneBtn.disabled) {
      doneBtn.click();
      uploaded = true;
      break;
    }
  }

  if (!uploaded) {
    document.querySelector('button[aria-label="Close"]')?.click();
    return { success: false, error: "Timeout waiting for Covidence server" };
  }

  await new Promise(r => setTimeout(r, 500));
  return { success: true };
}

// ==========================================
// MODULE 3: DOWNLOAD ALREADY-UPLOADED PDFS
// ==========================================
on('scanUploadedBtn', 'click', async () => {
  setStatus('uploadedStatus', "Expanding full-text sections and scanning...");
  try {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    const injection = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      func: scrapeUploadedPdfs
    });

    const found = injection?.[0]?.result;
    if (!found || found.length === 0) {
      setStatus('uploadedStatus', "No uploaded PDFs found on this page.");
      const area = document.getElementById('uploadedResultsArea');
      if (area) area.style.display = "none";
      return;
    }

    uploadedFiles = found;
    renderUploadedList();
  } catch (err) {
    console.error("Scan uploaded error:", err);
    setStatus('uploadedStatus', `Error: ${err.message}`, true);
  }
});

async function scrapeUploadedPdfs() {
  const closedFullTextBtns = document.querySelectorAll('button[data-pendo-key="show-full-text-button"]');
  closedFullTextBtns.forEach(btn => btn.click());
  if (closedFullTextBtns.length > 0) await new Promise(r => setTimeout(r, 600));

  const found = [];
  document.querySelectorAll('div[data-testclass="study"]').forEach(card => {
    let idAuthorYear = "";
    for (let p of card.querySelectorAll('p')) {
      if (p.textContent.trim().startsWith('#')) { idAuthorYear = p.textContent.trim(); break; }
    }
    const titleEl = card.querySelector('h3.webpack-pages-StudyList-StudyListItem-StudyReference-module__title, h3.webpack-components-core-Typography-components-Heading-Heading-module__heading');
    const title = titleEl ? titleEl.textContent.trim() : "Untitled";

    const links = card.querySelectorAll('a[data-pendo-key="reference-pdf-link"]');
    links.forEach((link, fileIdx) => {
      const href = link.href;
      if (!href) return;

      const labelText = (link.querySelector('span')?.textContent || link.textContent || "").trim();
      const isDirectPdf =
        href.includes("application%2Fpdf") ||
        href.toLowerCase().includes(".pdf") ||
        labelText.toLowerCase().endsWith(".pdf");

      found.push({
        idAuthorYear: idAuthorYear || "Study",
        title,
        originalName: labelText || "document.pdf",
        url: href,
        isDirectPdf,
        fileIndex: links.length > 1 ? fileIdx + 1 : 0
      });
    });
  });

  return found;
}

function renderUploadedList() {
  const listEl = document.getElementById('uploadedList');
  if (!listEl) return;
  listEl.innerHTML = "";
  document.getElementById('uploadedCount').innerText = uploadedFiles.length;

  uploadedFiles.forEach((item, idx) => {
    const div = document.createElement('div');
    div.className = "item";
    const badge = item.isDirectPdf
      ? `<span class="tag-found">Uploaded PDF</span>`
      : `<span class="tag-maybe">External Link</span>`;

    div.innerHTML = `
      <div class="item-header">
        <span>${escapeHtml(item.idAuthorYear)}</span>
        ${badge}
      </div>
      <div class="item-meta"><strong>Title:</strong> ${escapeHtml(item.title)}</div>
      <div class="item-meta"><strong>File:</strong> ${escapeHtml(item.originalName)}</div>
      <div class="item-actions" id="uploaded-action-${idx}">
        <a href="${escapeHtml(item.url)}" target="_blank">Open</a>
        <label style="margin-left: auto;">
          <input type="checkbox" class="uploaded-select" data-index="${idx}" ${item.isDirectPdf ? "checked" : ""}> Download
        </label>
      </div>
    `;
    listEl.appendChild(div);
  });

  document.getElementById('uploadedResultsArea').style.display = "block";
  const toggleAll = document.getElementById('toggleAllUploaded');
  if (toggleAll) toggleAll.checked = uploadedFiles.every(f => f.isDirectPdf);
  setStatus('uploadedStatus', `Found ${uploadedFiles.length} uploaded file(s) on this page.`);
}

on('toggleAllUploaded', 'change', (e) => {
  document.querySelectorAll('.uploaded-select').forEach(cb => {
    cb.checked = e.target.checked;
  });
});

on('downloadUploadedBtn', 'click', async () => {
  if (!browser?.downloads) {
    setStatus('uploadedStatus', "Missing 'downloads' permission — update manifest.json and reload the extension.", true);
    return;
  }

  const checkboxes = document.querySelectorAll('.uploaded-select:checked');
  if (checkboxes.length === 0) {
    setStatus('uploadedStatus', "No files selected.");
    return;
  }

  let started = 0;
  let failed = 0;

  for (let cb of checkboxes) {
    const idx = parseInt(cb.dataset.index, 10);
    const item = uploadedFiles[idx];
    const actionArea = document.getElementById(`uploaded-action-${idx}`);

    const baseName = item.idAuthorYear
      .replace(/[^a-zA-Z0-9_-]/g, "_")
      .replace(/_+/g, "_")
      .replace(/^_|_$/g, "");
    const suffix = item.fileIndex ? `_file${item.fileIndex}` : "";
    const fileName = `Covidence_Uploaded_PDFs/${baseName || "study"}${suffix}.pdf`;

    try {
      await browser.downloads.download({
        url: item.url,
        filename: fileName,
        saveAs: false,
        conflictAction: "uniquify"
      });
      started++;
      if (actionArea) actionArea.innerHTML = `<span style="color:#28a745; font-weight:bold; font-size:11px;">Downloaded ✓</span>`;
    } catch (err) {
      failed++;
      console.error("Download failed:", item, err);
      if (actionArea) actionArea.innerHTML = `<span style="color:#d32f2f; font-weight:bold; font-size:11px;">Failed: ${escapeHtml(err.message)}</span>`;
    }
  }

  setStatus('uploadedStatus', `Done: ${started} saved to Downloads/Covidence_Uploaded_PDFs/${failed ? ` (${failed} failed)` : ""}.`);
});

// ==========================================
// MODULE 4: SETTINGS
// ==========================================
on('saveSettingsBtn', 'click', async () => {
  try {
    if (!browser?.storage?.local) {
      setStatus('settingsStatus', "Missing 'storage' permission in manifest.json.", true);
      return;
    }
    const proxy1 = document.getElementById('proxy1Input')?.value.trim() || "";
    const proxy2 = document.getElementById('proxy2Input')?.value.trim() || "";
    /*
    const scihub = document.getElementById('scihubInput')?.value.trim() || "";
    */

    await browser.storage.local.set({ proxy1, proxy2 /*, scihub */ });
    SETTINGS = { proxy1, proxy2 /*, scihub */ };

    const statusEl = document.getElementById('settingsStatus');
    if (statusEl) {
      statusEl.style.color = "green";
      statusEl.innerText = "Saved! Re-scan papers to update links.";
      setTimeout(() => { statusEl.innerText = ""; }, 3000);
    }
  } catch (err) {
    setStatus('settingsStatus', `Save failed: ${err.message}`, true);
  }
});

// ==========================================
// MODULE 5: OPEN CSV VIEWER
// ==========================================
on('openViewerBtn', 'click', async (e) => {
  if (browser?.tabs?.create && browser?.runtime?.getURL) {
    e.preventDefault();
    try {
      await browser.tabs.create({ url: browser.runtime.getURL("viewer.html") });
    } catch (err) {
      window.open("viewer.html", "_blank");
    }
  }
});

function escapeHtml(str) {
  return str ? str.replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[m]) : "";
}