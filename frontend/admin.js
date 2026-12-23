const adminLoginView = document.getElementById("adminLoginView");
const adminDashboardView = document.getElementById("adminDashboardView");
const adminLoginForm = document.getElementById("adminLoginForm");
const adminLogoutBtn = document.getElementById("adminLogoutBtn");
const loginAlert = document.getElementById("loginAlert");
const dashboardAlert = document.getElementById("dashboardAlert");

const uploadForm = document.getElementById("uploadForm");
const uploadBtn = document.getElementById("uploadBtn");
const documentsTableBody = document.getElementById("documentsTableBody");

const statDocs = document.getElementById("statDocs");
const statChunks = document.getElementById("statChunks");
const statCategories = document.getElementById("statCategories");

function getToken() {
    return sessionStorage.getItem("campusgpt_admin_token");
}

function showAlert(element, message, type = "error") {
    element.textContent = message;
    element.className = `alert show alert-${type}`;
}

function hideAlert(element) {
    element.className = "alert";
    element.textContent = "";
}

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function showLoginScreen() {
    adminLoginView.classList.remove("hidden");
    adminDashboardView.classList.add("hidden");
    adminLogoutBtn.classList.add("hidden");
}

function showDashboardScreen() {
    adminLoginView.classList.add("hidden");
    adminDashboardView.classList.remove("hidden");
    adminLogoutBtn.classList.remove("hidden");
    loadDocuments();
}

// ---------- Admin Login ----------

adminLoginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(loginAlert);

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    try {
        const res = await fetch("/api/admin/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password }),
        });

        const data = await res.json();
        if (!res.ok) {
            showAlert(loginAlert, data.detail || "Login failed.", "error");
            return;
        }

        sessionStorage.setItem("campusgpt_admin_token", data.token);
        adminLoginForm.reset();
        showDashboardScreen();
    } catch (err) {
        showAlert(loginAlert, "Could not connect to server.", "error");
    }
});

// ---------- Admin Logout ----------

adminLogoutBtn.addEventListener("click", async () => {
    const token = getToken();
    if (token) {
        try {
            await fetch("/api/admin/logout", {
                method: "POST",
                headers: { Authorization: `Bearer ${token}` },
            });
        } catch (err) {
            // Ignore network errors on logout
        }
    }
    sessionStorage.removeItem("campusgpt_admin_token");
    hideAlert(dashboardAlert);
    showLoginScreen();
});

// ---------- Load Documents & Stats ----------

async function loadDocuments() {
    const token = getToken();
    if (!token) {
        showLoginScreen();
        return;
    }

    try {
        const res = await fetch("/api/admin/documents", {
            headers: { Authorization: `Bearer ${token}` },
        });

        if (res.status === 401) {
            sessionStorage.removeItem("campusgpt_admin_token");
            showLoginScreen();
            showAlert(loginAlert, "Session expired. Please log in again.", "error");
            return;
        }

        const data = await res.json();
        statDocs.textContent = data.stats.total_documents;
        statChunks.textContent = data.stats.total_chunks;
        statCategories.textContent = data.stats.total_categories;

        renderDocumentsTable(data.documents);
    } catch (err) {
        showAlert(dashboardAlert, "Failed to load uploaded documents.", "error");
    }
}

function renderDocumentsTable(docs) {
    if (!docs || docs.length === 0) {
        documentsTableBody.innerHTML = `
            <tr>
                <td colspan="6" class="empty-state">
                    No documents uploaded yet. Upload a PDF on the left to build the knowledge base.
                </td>
            </tr>
        `;
        return;
    }

    documentsTableBody.innerHTML = docs
        .map(
            (doc) => `
            <tr>
                <td><strong>${escapeHtml(doc.title)}</strong></td>
                <td><span class="cat-badge">${escapeHtml(doc.category)}</span></td>
                <td>${doc.page_count}</td>
                <td>${doc.chunk_count}</td>
                <td>${escapeHtml(doc.uploaded_at)}</td>
                <td>
                    <button
                        type="button"
                        class="btn btn-danger delete-doc-btn"
                        data-id="${doc.id}"
                        data-title="${escapeHtml(doc.title)}"
                    >
                        Delete
                    </button>
                </td>
            </tr>
        `
        )
        .join("");
}

// Event delegation for Delete buttons (handles quotes/special chars safely)
documentsTableBody.addEventListener("click", (e) => {
    const btn = e.target.closest(".delete-doc-btn");
    if (!btn) return;
    const docId = Number(btn.dataset.id);
    const docTitle = btn.dataset.title || "this document";
    handleDelete(docId, docTitle);
});

// ---------- Upload & Index PDF ----------

uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(dashboardAlert);

    const token = getToken();
    const title = document.getElementById("docTitle").value.trim();
    const category = document.getElementById("docCategory").value;
    const fileInput = document.getElementById("pdfFile");
    const file = fileInput.files[0];

    if (!file) {
        showAlert(dashboardAlert, "Please select a PDF file.", "error");
        return;
    }

    const formData = new FormData();
    formData.append("title", title);
    formData.append("category", category);
    formData.append("file", file);

    uploadBtn.disabled = true;
    uploadBtn.innerHTML = `<span class="spinner"></span> Indexing PDF...`;

    try {
        const res = await fetch("/api/admin/upload", {
            method: "POST",
            headers: { Authorization: `Bearer ${token}` },
            body: formData,
        });

        const data = await res.json();
        if (res.status === 401) {
            sessionStorage.removeItem("campusgpt_admin_token");
            showLoginScreen();
            return;
        }

        if (!res.ok) {
            showAlert(dashboardAlert, data.detail || "Failed to upload PDF.", "error");
            return;
        }

        showAlert(dashboardAlert, data.message, "success");
        uploadForm.reset();
        await loadDocuments();
    } catch (err) {
        showAlert(dashboardAlert, "Network error while uploading PDF.", "error");
    } finally {
        uploadBtn.disabled = false;
        uploadBtn.textContent = "Upload & Index PDF";
    }
});

// ---------- Delete Document ----------

async function handleDelete(docId, docTitle) {
    const confirmed = confirm(
        `Are you sure you want to delete "${docTitle}"? This will also remove it from the FAISS index.`
    );
    if (!confirmed) return;

    hideAlert(dashboardAlert);
    const token = getToken();

    try {
        const res = await fetch(`/api/admin/documents/${docId}`, {
            method: "DELETE",
            headers: { Authorization: `Bearer ${token}` },
        });

        const data = await res.json();
        if (!res.ok) {
            showAlert(dashboardAlert, data.detail || "Failed to delete document.", "error");
            return;
        }

        showAlert(dashboardAlert, data.message, "success");
        await loadDocuments();
    } catch (err) {
        showAlert(dashboardAlert, "Network error while deleting document.", "error");
    }
}

// Initialize view
if (getToken()) {
    showDashboardScreen();
} else {
    showLoginScreen();
}
