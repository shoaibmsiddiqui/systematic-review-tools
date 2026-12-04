# Covidence Helper (Firefox extension)

## Introduction

This browser extension adds a helper popup for Covidence review pages. It has four main workflows:

- **Copy Abstracts** opens closed abstracts on the current page and copies each study's Covidence identifier, title, and abstract to the clipboard.
- **Find & Upload** searches current-page studies for full-text links. It checks LibKey links, Unpaywall, Dissemin, Europe PMC, and then the configured institutional proxy URLs. Results are grouped into candidate links and items requiring manual lookup.
- **Uploaded PDFs** finds PDF links already attached to current-page studies and can download selected files to `Downloads/Covidence_Uploaded_PDFs/`.
- **CSV Viewer** opens a local viewer for a screening CSV, with decision filtering, free-text search, study navigation, and copying the study ID.

The extension reads Covidence page elements and uses DOM selectors that may change when Covidence updates its interface. The automatic batch upload in **Find & Upload** is experimental: it fetches candidate URLs and tries to drive Covidence's upload dialog, but may fail due to access restrictions, authentication, CORS, or interface changes. Preview and verify each PDF, confirm you have rights to use it, and verify any upload in Covidence. Do not treat a "ready" label as proof that a PDF is valid or eligible.

## Requirements

- Mozilla Firefox.
- A Covidence page you are authorized to access.
- Optional: valid institutional proxy URL prefixes for your library access.

There is no build step or package installation.

## Install for development/testing

1. In Firefox, open `about:debugging#/runtime/this-firefox`.
2. Choose **Load Temporary Add-on...**.
3. Select this folder's `manifest.json`.
4. Open or refresh your Covidence review tab, then open the extension from the toolbar.

Temporary add-ons are removed when Firefox restarts. For repeated use, load the add-on again or package/sign it through the normal Firefox distribution process.

The manifest requests active-tab access, scripting, local storage, downloads, tabs, and broad HTTPS host access. These permissions support interaction with Covidence pages and external PDF/metadata sources. Review the manifest and grant permissions only if you are comfortable with them.

## Use

### Copy abstracts

Open a Covidence page containing the studies, open the extension, select **Copy Abstracts**, and click **Copy All Abstracts**. The copied text contains each study ID, title, and abstract. Check the clipboard output before using it elsewhere.

### Find full texts

Open the relevant Covidence study list page and select **Find & Upload** → **Run Background Waterfall**. Review all candidate URLs with **Preview PDF**. Items without a candidate require manual lookup. The service waterfall prioritizes Covidence's LibKey link, then open-access metadata endpoints, then the saved institutional proxy prefixes.

The **Upload Confirmed PDFs to Covidence** action is a work in progress. It may not work for all sources or Covidence interface states; use it only after confirming the preview, and verify the resulting attachment yourself.

To configure library access, enter authorized proxy URL prefixes in **Settings**. A prefix commonly ends with `login?url=`. The extension stores these values in Firefox local extension storage. Default proxy values are examples and may not apply to your institution. The former Sci-Hub resolver and settings UI are retained as comments but disabled; do not enable them unless you have reviewed applicable access rights and law.

### Download already-uploaded PDFs

Select **Uploaded PDFs** → **Find Uploaded PDFs on Page**, review the list, select files, and click **Download Selected PDFs**. Files are saved under `Downloads/Covidence_Uploaded_PDFs/`; the browser may apply a unique suffix if a name already exists.

### Review a CSV

Choose **Open CSV Side-by-Side Viewer**, select **Load CSV**, and open a CSV file. The viewer detects common columns for study ID, title, decision, and exclusion reason. Use the decision filter, search box, dropdown, or arrow keys to navigate.

## Privacy and limitations

- No API key or backend is used by this extension.
- Covidence page information and DOI queries are used to find links through the configured third-party services. The extension downloads candidate files only when you choose the upload action.
- Site selectors and upload dialog controls are implementation details, not a stable Covidence API.
- The extension does not determine copyright, access rights, or study eligibility.
- Sci-Hub-related code and UI remain commented out and inactive.
