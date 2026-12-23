const studentLoginView = document.getElementById("studentLoginView");
const chatView = document.getElementById("chatView");
const studentLoginForm = document.getElementById("studentLoginForm");
const studentLoginAlert = document.getElementById("studentLoginAlert");
const studentPill = document.getElementById("studentPill");
const studentLogoutBtn = document.getElementById("studentLogoutBtn");

const chatMessages = document.getElementById("chatMessages");
const welcomeBox = document.getElementById("welcomeBox");
const chatForm = document.getElementById("chatForm");
const questionInput = document.getElementById("questionInput");
const sendBtn = document.getElementById("sendBtn");
const categoryFilter = document.getElementById("categoryFilter");
const clearChatBtn = document.getElementById("clearChatBtn");

// ---------- Simple Student Session ----------

function loadStudentSession() {
    const saved = sessionStorage.getItem("campusgpt_student");
    if (!saved) {
        studentLoginView.classList.remove("hidden");
        chatView.classList.add("hidden");
        studentPill.classList.add("hidden");
        studentLogoutBtn.classList.add("hidden");
        return;
    }

    const student = JSON.parse(saved);
    studentPill.textContent = `${student.name} (${student.roll})`;
    studentPill.classList.remove("hidden");
    studentLogoutBtn.classList.remove("hidden");
    studentLoginView.classList.add("hidden");
    chatView.classList.remove("hidden");
    questionInput.focus();
}

studentLoginForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const name = document.getElementById("studentName").value.trim();
    const roll = document.getElementById("studentRoll").value.trim();

    if (!name || !roll) {
        studentLoginAlert.textContent = "Please enter both your name and roll number.";
        studentLoginAlert.classList.add("show");
        return;
    }

    studentLoginAlert.classList.remove("show");
    sessionStorage.setItem("campusgpt_student", JSON.stringify({ name, roll }));
    loadStudentSession();
});

studentLogoutBtn.addEventListener("click", () => {
    sessionStorage.removeItem("campusgpt_student");
    resetChatUI();
    loadStudentSession();
});

// ---------- Chat Helpers ----------

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function formatBotText(rawText) {
    // Safe HTML escaping + basic bold and line-break formatting
    let safe = escapeHtml(rawText);
    safe = safe.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\n/g, "<br>");
    return safe;
}

function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendMessage(role, text, sources = []) {
    if (welcomeBox) {
        welcomeBox.classList.add("hidden");
    }

    const msgDiv = document.createElement("div");
    msgDiv.className = `message ${role}`;

    const bubble = document.createElement("div");
    bubble.className = "bubble";

    if (role === "user") {
        bubble.textContent = text;
    } else {
        bubble.innerHTML = formatBotText(text);

        if (sources && sources.length > 0) {
            const sourcesDiv = document.createElement("div");
            sourcesDiv.className = "sources-list";

            sources.forEach((src) => {
                const badge = document.createElement("span");
                badge.className = "source-badge";
                badge.textContent = `Source: ${src.document_title} (${src.category}) — Page ${src.page_number}`;
                sourcesDiv.appendChild(badge);
            });

            bubble.appendChild(sourcesDiv);
        }
    }

    msgDiv.appendChild(bubble);
    chatMessages.appendChild(msgDiv);
    scrollToBottom();
    return msgDiv;
}

function appendLoadingBubble() {
    if (welcomeBox) {
        welcomeBox.classList.add("hidden");
    }

    const msgDiv = document.createElement("div");
    msgDiv.className = "message bot";
    msgDiv.innerHTML = `
        <div class="bubble">
            <div class="typing-dots">
                <span></span><span></span><span></span>
            </div>
        </div>
    `;
    chatMessages.appendChild(msgDiv);
    scrollToBottom();
    return msgDiv;
}

function resetChatUI() {
    const messages = chatMessages.querySelectorAll(".message");
    messages.forEach((m) => m.remove());
    if (welcomeBox) {
        welcomeBox.classList.remove("hidden");
    }
}

async function sendQuestion(questionText) {
    const question = questionText.trim();
    if (!question) return;

    appendMessage("user", question);
    questionInput.value = "";
    questionInput.disabled = true;
    sendBtn.disabled = true;

    const loadingNode = appendLoadingBubble();

    try {
        const response = await fetch("/api/student/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                question: question,
                category: categoryFilter.value,
            }),
        });

        const data = await response.json();
        loadingNode.remove();

        if (!response.ok) {
            appendMessage("bot error", data.detail || "Unable to fetch an answer right now.");
            return;
        }

        appendMessage("bot", data.answer, data.sources || []);
    } catch (error) {
        loadingNode.remove();
        appendMessage("bot error", "Network error: Could not connect to the CampusGPT backend.");
    } finally {
        questionInput.disabled = false;
        sendBtn.disabled = false;
        questionInput.focus();
    }
}

chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendQuestion(questionInput.value);
});

clearChatBtn.addEventListener("click", () => {
    resetChatUI();
    questionInput.focus();
});

// Sample prompt buttons
document.querySelectorAll(".prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
        sendQuestion(chip.textContent);
    });
});

// Initialize on load
loadStudentSession();
