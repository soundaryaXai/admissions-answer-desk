(() => {
  const SESSION_KEY = "admissions_assistant_session_id";
  let sessionId = sessionStorage.getItem(SESSION_KEY);
  if (!sessionId) {
    sessionId =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID().replace(/-/g, "")
        : "sess_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    sessionStorage.setItem(SESSION_KEY, sessionId);
  }

  const state = {
    maxQuestionChars: 500,
    maxUploadMb: 5,
    busy: false,
    followupQuestions: {},
  };

  // DOM references
  const askForm = document.getElementById("ask-form");
  const questionInput = document.getElementById("question-input");
  const askButton = document.getElementById("ask-button");
  const charCount = document.getElementById("char-count");
  const errorBanner = document.getElementById("error-banner");
  const sampleContainer = document.getElementById("sample-questions");
  const loadingState = document.getElementById("loading-state");
  const emptyState = document.getElementById("empty-state");
  const answersList = document.getElementById("answers-list");

  const instituteNameEl = document.getElementById("institute-name");
  const footerContactEl = document.getElementById("footer-contact");
  const docCountEl = document.getElementById("doc-count");
  const sharedDocsList = document.getElementById("shared-docs-list");
  const sessionDocsList = document.getElementById("session-docs-list");
  const maxUploadMbEl = document.getElementById("max-upload-mb");
  const uploadForm = document.getElementById("upload-form");
  const fileInput = document.getElementById("file-input");
  const uploadButton = document.getElementById("upload-button");
  const uploadStatus = document.getElementById("upload-status");

  const panelBackdrop = document.getElementById("panel-backdrop");
  const sourcePanel = document.getElementById("source-panel");
  const panelFile = document.getElementById("panel-file");
  const panelTitle = document.getElementById("panel-title");
  const panelPassage = document.getElementById("panel-passage");
  const closePanelBtn = document.getElementById("close-panel-btn");
  const exampleInlineCite = document.getElementById("example-inline-cite");
  const exampleFootnoteBtn = document.getElementById("example-footnote-btn");

  const EXAMPLE_CITATION = {
    index: 1,
    chunk_id: "fee_brochure_pdf_p1_c1",
    label: "Fee brochure, page 1",
    source_file: "fee_brochure.pdf",
    page: 1,
    passage:
      "| Course Name | Annual Tuition | Study Material | Registration |\n" +
      "| --- | --- | --- | --- |\n" +
      "| JEE Pinnacle (2-Year) | INR 1,45,000 | INR 12,000 | INR 5,000 |\n" +
      "| JEE Sprint (1-Year) | INR 1,42,000 | INR 10,000 | INR 5,000 |\n" +
      "| JEE Dropper Ranker | INR 1,18,000 | INR 10,000 | INR 5,000 |\n" +
      "| NEET Sankalp (2-Year) | INR 1,35,000 | INR 11,000 | INR 5,000 |\n" +
      "| NEET Repeaters (10-Mo) | INR 1,15,000 | INR 9,000 | INR 5,000 |\n" +
      "| Foundation Class 9 | INR 54,000 | INR 6,000 | INR 3,000 |\n" +
      "| Foundation Class 10 | INR 58,000 | INR 6,000 | INR 3,000 |",
    quote: "JEE Pinnacle (2-Year) | INR 1,45,000",
  };

  function showError(message) {
    errorBanner.textContent = message;
    errorBanner.hidden = false;
  }

  function clearError() {
    errorBanner.textContent = "";
    errorBanner.hidden = true;
  }

  function updateCharCount() {
    const len = questionInput.value.length;
    charCount.textContent = `${len} / ${state.maxQuestionChars}`;
  }

  function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function openSourcePanel(citation) {
    panelFile.textContent =
      citation.page !== null && citation.page !== undefined
        ? `${citation.source_file} · Page ${citation.page}`
        : `${citation.source_file} · FAQ`;
    panelTitle.textContent = citation.label;
    panelPassage.innerHTML = "";

    const passage = citation.passage || "";
    const quote = (citation.quote || "").trim();

    if (quote) {
      // Match quote flexibly across whitespace/newlines
      const pattern = quote.split(/\s+/).map(escapeRegExp).join("\\s+");
      const regex = new RegExp(pattern, "i");
      const match = regex.exec(passage);
      if (match) {
        const before = passage.slice(0, match.index);
        const matched = passage.slice(match.index, match.index + match[0].length);
        const after = passage.slice(match.index + match[0].length);

        panelPassage.appendChild(document.createTextNode(before));
        const mark = document.createElement("mark");
        mark.className = "passage-highlight";
        mark.textContent = matched;
        panelPassage.appendChild(mark);
        panelPassage.appendChild(document.createTextNode(after));
      } else {
        panelPassage.textContent = passage;
      }
    } else {
      panelPassage.textContent = passage;
    }

    panelBackdrop.hidden = false;
    sourcePanel.hidden = false;
    closePanelBtn.focus();
  }

  function closeSourcePanel() {
    panelBackdrop.hidden = true;
    sourcePanel.hidden = true;
  }

  function renderAnswerTextWithMarkers(container, answerText, citations) {
    const byIndex = new Map(citations.map((c) => [c.index, c]));
    const parts = answerText.split(/(\[\d+\])/g);

    for (const part of parts) {
      const m = /^\[(\d+)\]$/.exec(part);
      if (m) {
        const idx = Number(m[1]);
        const cit = byIndex.get(idx);
        if (cit) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "inline-cite";
          btn.textContent = `[${idx}]`;
          btn.title = `Open source: ${cit.label}`;
          btn.addEventListener("click", () => openSourcePanel(cit));
          container.appendChild(btn);
          continue;
        }
      }
      container.appendChild(document.createTextNode(part));
    }
  }

  function pickFollowups(data) {
    const groups = state.followupQuestions || {};
    const qLower = (data.question || "").toLowerCase();
    const sourcesText = (data.citations || []).map((c) => c.source_file || "").join(" ").toLowerCase();
    const combined = `${qLower} ${sourcesText}`;

    let topic = "general";
    if (/refund|withdraw|cancel/.test(combined)) {
      topic = "refunds";
    } else if (/fee|tuition|instalment|discount|scholarship|mst|gst|cash/.test(combined)) {
      topic = "fees";
    } else if (/batch|timing|duration|month|weekend|weekday|transfer|course/.test(combined)) {
      topic = "batches";
    } else if (/eligib|document|date|start|late|attendance|admission|marks/.test(combined)) {
      topic = "admissions";
    }

    const primary = Array.isArray(groups[topic]) ? groups[topic] : [];
    const fallback = Array.isArray(groups.general) ? groups.general : [];
    const pool = [...primary, ...fallback];

    const seen = new Set([qLower.trim()]);
    const chosen = [];
    for (const q of pool) {
      const norm = q.toLowerCase().trim();
      if (!seen.has(norm)) {
        seen.add(norm);
        chosen.push(q);
      }
      if (chosen.length >= 3) break;
    }
    return chosen;
  }

  async function sendWrongAnswerReport(data, buttonEl, statusEl) {
    buttonEl.disabled = true;
    statusEl.textContent = "Saving report…";
    statusEl.hidden = false;

    try {
      const res = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: data.question,
          answer: data.answer,
          answered: Boolean(data.answered),
          citation_labels: (data.citations || []).map((c) => c.label),
        }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        statusEl.textContent = body.detail || "Could not save report right now.";
        buttonEl.disabled = false;
        return;
      }
      buttonEl.textContent = "Reported";
      statusEl.textContent = body.message || "Reported. Saved without personal details.";
    } catch (_err) {
      statusEl.textContent = "Could not save report right now.";
      buttonEl.disabled = false;
    }
  }

  function prependAnswerEntry(data) {
    emptyState.hidden = true;

    const article = document.createElement("article");
    article.className = "answer-entry";

    const heading = document.createElement("h2");
    heading.className = "answer-question";
    heading.textContent = data.question;
    article.appendChild(heading);

    if (data.answered) {
      const body = document.createElement("p");
      body.className = "answer-body";
      renderAnswerTextWithMarkers(body, data.answer, data.citations || []);
      article.appendChild(body);

      if (data.citations && data.citations.length > 0) {
        const sourcesBlock = document.createElement("div");
        sourcesBlock.className = "sources-block";

        const countLabel = document.createElement("p");
        countLabel.className = "sources-count";
        countLabel.textContent =
          data.citations.length === 1 ? "1 source" : `${data.citations.length} sources`;
        sourcesBlock.appendChild(countLabel);

        const list = document.createElement("ul");
        list.className = "footnotes-list";
        for (const cit of data.citations) {
          const li = document.createElement("li");
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "footnote-button";
          btn.textContent = `[${cit.index}] ${cit.label}`;
          btn.addEventListener("click", () => openSourcePanel(cit));
          li.appendChild(btn);
          list.appendChild(li);
        }
        sourcesBlock.appendChild(list);
        article.appendChild(sourcesBlock);
      }
    } else {
      const box = document.createElement("div");
      box.className = "refusal-box";

      const msg = document.createElement("p");
      msg.className = "refusal-message";
      msg.textContent = data.answer;
      box.appendChild(msg);

      if (data.contact) {
        const contact = document.createElement("p");
        contact.className = "refusal-contact";
        contact.textContent = `${data.contact.phone} · ${data.contact.hours}`;
        box.appendChild(contact);

        const actions = document.createElement("div");
        actions.className = "contact-actions";

        const demoNote = document.createElement("p");
        demoNote.className = "contact-demo-note";
        demoNote.hidden = true;

        const showDemoContactNotice = (actionLabel) => {
          demoNote.textContent = `Demo mode: "${actionLabel}" does not dial or message anyone. In a live deployment, this would connect to ${data.contact.phone} (${data.contact.hours}).`;
          demoNote.hidden = false;
        };

        const callBtn = document.createElement("button");
        callBtn.type = "button";
        callBtn.className = "secondary-button";
        callBtn.textContent = "Call front desk";
        callBtn.addEventListener("click", () => showDemoContactNotice("Call front desk"));

        const msgBtn = document.createElement("button");
        msgBtn.type = "button";
        msgBtn.className = "secondary-button";
        msgBtn.textContent = "Message front desk";
        msgBtn.addEventListener("click", () => showDemoContactNotice("Message front desk"));

        actions.appendChild(callBtn);
        actions.appendChild(msgBtn);
        box.appendChild(actions);
        box.appendChild(demoNote);
      }
      article.appendChild(box);
    }

    // Anonymous "Report wrong answer" control (no personal details saved)
    const actionsRow = document.createElement("div");
    actionsRow.className = "entry-actions-row";

    const reportBtn = document.createElement("button");
    reportBtn.type = "button";
    reportBtn.className = "report-button";
    reportBtn.textContent = "Report wrong answer";

    const reportStatus = document.createElement("p");
    reportStatus.className = "report-status";
    reportStatus.hidden = true;

    reportBtn.addEventListener("click", () =>
      sendWrongAnswerReport(data, reportBtn, reportStatus)
    );
    actionsRow.appendChild(reportBtn);
    actionsRow.appendChild(reportStatus);
    article.appendChild(actionsRow);

    // Follow-up chips using only tested, answerable questions
    const followups = pickFollowups(data);
    if (followups.length > 0) {
      const fBlock = document.createElement("div");
      fBlock.className = "followups-block";

      const fLabel = document.createElement("p");
      fLabel.className = "followups-label";
      fLabel.textContent = "Related questions";
      fBlock.appendChild(fLabel);

      const fList = document.createElement("div");
      fList.className = "followup-list";
      for (const fq of followups) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "followup-chip";
        chip.textContent = fq;
        chip.addEventListener("click", () => {
          questionInput.value = fq;
          updateCharCount();
          submitQuestion(fq);
        });
        fList.appendChild(chip);
      }
      fBlock.appendChild(fList);
      article.appendChild(fBlock);
    }

    answersList.prepend(article);
  }

  async function submitQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    clearError();

    if (!question) {
      showError("Please enter a question about admissions.");
      return;
    }
    if (question.length > state.maxQuestionChars) {
      showError(`Please keep your question under ${state.maxQuestionChars} characters.`);
      return;
    }
    if (state.busy) return;

    state.busy = true;
    askButton.disabled = true;
    loadingState.hidden = false;

    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, session_id: sessionId }),
      });

      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(body.detail || "Something went wrong while looking up your question.");
        return;
      }

      prependAnswerEntry(body);
      questionInput.value = "";
      updateCharCount();
    } catch (_err) {
      showError("Could not reach the admissions desk server. Please try again.");
    } finally {
      state.busy = false;
      askButton.disabled = false;
      loadingState.hidden = true;
    }
  }

  async function loadDocuments() {
    try {
      const res = await fetch(`/api/documents?session_id=${encodeURIComponent(sessionId)}`);
      if (!res.ok) return;
      const data = await res.json();

      sharedDocsList.innerHTML = "";
      if (data.shared && data.shared.length > 0) {
        for (const name of data.shared) {
          const li = document.createElement("li");
          li.textContent = name;
          sharedDocsList.appendChild(li);
        }
      } else {
        const li = document.createElement("li");
        li.className = "muted-item";
        li.textContent = "No preloaded brochures found.";
        sharedDocsList.appendChild(li);
      }

      sessionDocsList.innerHTML = "";
      if (data.session && data.session.length > 0) {
        for (const name of data.session) {
          const li = document.createElement("li");
          li.textContent = name;
          sessionDocsList.appendChild(li);
        }
      } else {
        const li = document.createElement("li");
        li.className = "muted-item";
        li.textContent = "No session files uploaded yet.";
        sessionDocsList.appendChild(li);
      }

      const total = (data.shared ? data.shared.length : 0) + (data.session ? data.session.length : 0);
      docCountEl.textContent = String(total);
    } catch (_err) {
      // Non-fatal
    }
  }

  async function loadMeta() {
    try {
      const res = await fetch("/api/meta");
      if (!res.ok) return;
      const meta = await res.json();

      if (meta.institute_name) {
        instituteNameEl.textContent = meta.institute_name;
        document.title = meta.institute_name;
      }
      if (meta.contact) {
        footerContactEl.textContent = `Front desk: ${meta.contact.phone} · ${meta.contact.hours}`;
      }
      if (meta.limits) {
        state.maxQuestionChars = meta.limits.max_question_chars || 500;
        state.maxUploadMb = meta.limits.max_upload_mb || 5;
        questionInput.maxLength = state.maxQuestionChars;
        maxUploadMbEl.textContent = String(state.maxUploadMb);
        updateCharCount();
      }
      if (meta.followup_questions && typeof meta.followup_questions === "object") {
        state.followupQuestions = meta.followup_questions;
      }
      if (Array.isArray(meta.sample_question_groups) && meta.sample_question_groups.length > 0) {
        sampleContainer.innerHTML = "";
        for (const grp of meta.sample_question_groups) {
          const groupEl = document.createElement("div");
          groupEl.className = "sample-group";

          const titleEl = document.createElement("h3");
          titleEl.className = "sample-group-title";
          titleEl.textContent = grp.group;
          groupEl.appendChild(titleEl);

          const btnRow = document.createElement("div");
          btnRow.className = "sample-group-buttons";
          for (const q of grp.questions || []) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "sample-button";
            btn.textContent = q;
            btn.addEventListener("click", () => {
              questionInput.value = q;
              updateCharCount();
              submitQuestion(q);
            });
            btnRow.appendChild(btn);
          }
          groupEl.appendChild(btnRow);
          sampleContainer.appendChild(groupEl);
        }
      } else if (Array.isArray(meta.sample_questions)) {
        sampleContainer.innerHTML = "";
        for (const q of meta.sample_questions) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "sample-button";
          btn.textContent = q;
          btn.addEventListener("click", () => {
            questionInput.value = q;
            updateCharCount();
            submitQuestion(q);
          });
          sampleContainer.appendChild(btn);
        }
      }
    } catch (_err) {
      // Non-fatal
    }
  }

  askForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitQuestion(questionInput.value);
  });

  questionInput.addEventListener("input", updateCharCount);
  questionInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion(questionInput.value);
    }
  });

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    uploadStatus.hidden = true;
    uploadStatus.classList.remove("is-error");

    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      uploadStatus.textContent = "Choose a .pdf or .txt file first.";
      uploadStatus.classList.add("is-error");
      uploadStatus.hidden = false;
      return;
    }

    if (file.size > state.maxUploadMb * 1024 * 1024) {
      uploadStatus.textContent = `File exceeds the ${state.maxUploadMb} MB limit.`;
      uploadStatus.classList.add("is-error");
      uploadStatus.hidden = false;
      return;
    }

    uploadButton.disabled = true;
    uploadStatus.textContent = "Processing document…";
    uploadStatus.hidden = false;

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("session_id", sessionId);

      const res = await fetch("/api/upload", {
        method: "POST",
        body: formData,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        uploadStatus.textContent = body.detail || "Upload failed.";
        uploadStatus.classList.add("is-error");
        return;
      }

      const pageNote =
        body.pages_processed !== null && body.pages_processed !== undefined
          ? `${body.pages_processed} page(s), `
          : "";
      uploadStatus.textContent = `Added "${body.source_file}" (${pageNote}${body.chunks_indexed} passages) to your session.`;
      fileInput.value = "";
      await loadDocuments();
    } catch (_err) {
      uploadStatus.textContent = "Could not upload the file. Please try again.";
      uploadStatus.classList.add("is-error");
    } finally {
      uploadButton.disabled = false;
    }
  });

  if (exampleInlineCite) {
    exampleInlineCite.addEventListener("click", () => openSourcePanel(EXAMPLE_CITATION));
  }
  if (exampleFootnoteBtn) {
    exampleFootnoteBtn.addEventListener("click", () => openSourcePanel(EXAMPLE_CITATION));
  }

  closePanelBtn.addEventListener("click", closeSourcePanel);
  panelBackdrop.addEventListener("click", closeSourcePanel);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !sourcePanel.hidden) {
      closeSourcePanel();
    }
  });

  updateCharCount();
  loadMeta();
  loadDocuments();
})();
