let headers = [];
let rows = [];
let filteredIndices = [];
let currentPos = 0;
let colMap = { id: null, title: null, decision: null, excludeReason: null };

function parseCSV(text) {
  const clean = text.replace(/^\uFEFF/, "");
  const result = [];
  let row = [];
  let field = "";
  let inQuotes = false;

  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    const next = clean[i + 1];

    if (inQuotes) {
      if (ch === '"' && next === '"') {
        field += '"';
        i++;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        field += ch;
      }
    } else {
      if (ch === '"') {
        inQuotes = true;
      } else if (ch === ',') {
        row.push(field);
        field = "";
      } else if (ch === '\r' && next === '\n') {
        row.push(field);
        result.push(row);
        row = [];
        field = "";
        i++;
      } else if (ch === '\n' || ch === '\r') {
        row.push(field);
        result.push(row);
        row = [];
        field = "";
      } else {
        field += ch;
      }
    }
  }
  if (field.length > 0 || row.length > 0) {
    row.push(field);
    result.push(row);
  }
  return result.filter(r => r.some(cell => cell.trim() !== ""));
}

function detectColumns(hdrs) {
  const find = (patterns) => hdrs.find(h => patterns.some(p => p.test(h.trim().toLowerCase()))) || null;
  return {
    id: find([/^#$/, /^covidence\s*#/, /^study\s*#/, /^ref(erence)?\s*id/, /^id$/]),
    title: find([/^title$/, /article\s*title/, /study\s*title/]),
    decision: find([/^decision$/, /^my_decision$/, /include.*exclude/, /^vote$/, /^verdict$/, /^recommendation$/, /^status$/]),
    excludeReason: find([/^exclude_reason$/, /^exclusion[_\s]*reason$/, /^reason$/])
  };
}

function getBadgeClass(val) {
  const v = (val || "").trim().toLowerCase();
  if (/\b(include|yes|accept)\b/.test(v)) return "badge badge-include";
  if (/\b(exclude|no|reject)\b/.test(v)) return "badge badge-exclude";
  if (/\b(maybe|unsure|unclear|review)\b/.test(v)) return "badge badge-maybe";
  return "badge badge-neutral";
}

document.getElementById('csvFileInput').addEventListener('change', (e) => {
  const file = e.target.files?.[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = () => {
    const parsed = parseCSV(reader.result);
    if (parsed.length < 2) {
      document.getElementById('statusBar').innerText = "CSV appears empty.";
      return;
    }

    headers = parsed[0].map(h => h.trim());
    colMap = detectColumns(headers);

    rows = parsed.slice(1).map(raw => {
      const obj = {};
      headers.forEach((h, i) => { obj[h] = raw[i] !== undefined ? raw[i].trim() : ""; });
      return obj;
    });

    populateFilterSelect();
    document.getElementById('emptyState').style.display = "none";
    document.getElementById('navBar').style.display = "flex";
    document.getElementById('studyPane').style.display = "block";
    document.getElementById('statusBar').innerText = `${file.name} (${rows.length})`;

    applyFilters();
  };
  reader.readAsText(file);
});

function populateFilterSelect() {
  const sel = document.getElementById('filterSelect');
  sel.innerHTML = `<option value="all">All (${rows.length})</option>`;
  if (!colMap.decision) return;

  const counts = {};
  rows.forEach(r => {
    const d = r[colMap.decision] || "(Blank)";
    counts[d] = (counts[d] || 0) + 1;
  });

  Object.entries(counts).forEach(([label, count]) => {
    const opt = document.createElement('option');
    opt.value = label;
    opt.textContent = `${label} (${count})`;
    sel.appendChild(opt);
  });
}

function applyFilters() {
  const filterVal = document.getElementById('filterSelect').value;
  const query = document.getElementById('searchInput').value.trim().toLowerCase();

  filteredIndices = [];
  rows.forEach((r, idx) => {
    if (filterVal !== "all" && colMap.decision) {
      const d = r[colMap.decision] || "(Blank)";
      if (d !== filterVal) return;
    }
    if (query) {
      const hay = Object.values(r).join(" ").toLowerCase();
      if (!hay.includes(query)) return;
    }
    filteredIndices.push(idx);
  });

  currentPos = 0;
  populateJumpSelect();
  renderCurrent();
}

function populateJumpSelect() {
  const sel = document.getElementById('jumpSelect');
  sel.innerHTML = "";
  filteredIndices.forEach((rowIdx, pos) => {
    const r = rows[rowIdx];
    const idLabel = colMap.id ? r[colMap.id] : `#${rowIdx + 1}`;
    const decLabel = colMap.decision && r[colMap.decision] ? `[${r[colMap.decision]}] ` : "";
    const titleLabel = colMap.title ? r[colMap.title].slice(0, 60) : "";
    const opt = document.createElement('option');
    opt.value = pos;
    opt.textContent = `${decLabel}${idLabel} ${titleLabel}`;
    sel.appendChild(opt);
  });
}

function appendFieldRow(container, label, value, isHighlighted) {
  if (value === undefined || value === "") return;

  const rowDiv = document.createElement('div');
  rowDiv.className = "csv-row";

  const keyDiv = document.createElement('div');
  keyDiv.className = "csv-key";
  keyDiv.textContent = label;

  const valDiv = document.createElement('div');
  valDiv.className = "csv-val" + (isHighlighted ? " highlight-val" : "");
  valDiv.textContent = value;

  rowDiv.appendChild(keyDiv);
  rowDiv.appendChild(valDiv);
  container.appendChild(rowDiv);
}

function renderCurrent() {
  const counterEl = document.getElementById('counterText');
  const fieldsEl = document.getElementById('csvFields');
  const badgeEl = document.getElementById('decisionBadge');
  const copyBtn = document.getElementById('copyIdBtn');

  if (filteredIndices.length === 0) {
    counterEl.innerText = "0 / 0";
    document.getElementById('studyId').innerText = "";
    document.getElementById('studyTitle').innerText = "No matching rows";
    badgeEl.style.display = "none";
    copyBtn.style.display = "none";
    fieldsEl.innerHTML = "";
    return;
  }

  const rowIdx = filteredIndices[currentPos];
  const r = rows[rowIdx];

  counterEl.innerText = `${currentPos + 1} / ${filteredIndices.length}`;
  document.getElementById('jumpSelect').value = currentPos;

  const idText = colMap.id ? r[colMap.id] : `Row #${rowIdx + 1}`;
  const titleText = colMap.title ? r[colMap.title] : "";
  const decText = colMap.decision ? r[colMap.decision] : "";

  document.getElementById('studyId').innerText = idText;
  copyBtn.style.display = colMap.id && r[colMap.id] ? "inline-block" : "none";
  document.getElementById('studyTitle').innerText = titleText;

  if (decText) {
    badgeEl.style.display = "inline-block";
    badgeEl.className = getBadgeClass(decText);
    badgeEl.textContent = decText;
  } else {
    badgeEl.style.display = "none";
  }

  fieldsEl.innerHTML = "";

  // 1. Decision at the top (highlighted)
  if (colMap.decision) {
    appendFieldRow(fieldsEl, colMap.decision, r[colMap.decision], true);
  }

  // 2. exclude_reason directly underneath (highlighted the same way)
  if (colMap.excludeReason) {
    appendFieldRow(fieldsEl, colMap.excludeReason, r[colMap.excludeReason], true);
  }

  // 3. All remaining CSV columns
  headers.forEach(h => {
    if (h === colMap.id || h === colMap.title || h === colMap.decision || h === colMap.excludeReason) return;
    appendFieldRow(fieldsEl, h, r[h], false);
  });

  document.getElementById('studyPane').scrollTop = 0;
}

function step(delta) {
  if (filteredIndices.length === 0) return;
  currentPos = Math.max(0, Math.min(filteredIndices.length - 1, currentPos + delta));
  renderCurrent();
}

document.getElementById('prevBtn').addEventListener('click', () => step(-1));
document.getElementById('nextBtn').addEventListener('click', () => step(1));
document.getElementById('jumpSelect').addEventListener('change', (e) => {
  currentPos = parseInt(e.target.value, 10);
  renderCurrent();
});
document.getElementById('filterSelect').addEventListener('change', applyFilters);
document.getElementById('searchInput').addEventListener('input', applyFilters);

document.getElementById('copyIdBtn').addEventListener('click', () => {
  if (filteredIndices.length === 0 || !colMap.id) return;
  const rawId = rows[filteredIndices[currentPos]][colMap.id] || "";
  const cleanNum = rawId.replace(/^#/, "").split(/\s+/)[0];
  navigator.clipboard.writeText(cleanNum);
  const btn = document.getElementById('copyIdBtn');
  btn.textContent = "Copied!";
  setTimeout(() => { btn.textContent = "Copy #"; }, 1200);
});

document.addEventListener('keydown', (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "ArrowRight") step(1);
});