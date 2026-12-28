# 1-Minute Demo Video Script — Source-Cited Admissions Assistant

**Target length:** 55–60 seconds  
**Audience:** Prospective freelance clients (coaching institutes, training centers, schools, clinics, or any business with repetitive front-desk document queries)  
**Screen setup:** Browser open to the Admissions Desk (`http://127.0.0.1:8000/`) at desktop width, plus a quick resize to mobile width at the end.

---

### [0:00 – 0:10] Hook & Problem
- **Visual:** Clean paper-white landing page showing `"Ask us about admissions"` and sample questions.
- **Narration:**  
  *"Front-desk staff answer the same questions about fees, batches, eligibility, and refunds all day. A generic chatbot can invent numbers — which is risky when money and admissions are involved."*

### [0:10 – 0:25] Cited Answer & Side-Panel Verification
- **Action:** Click `"What is the annual tuition fee for JEE Pinnacle?"`. Show `"Looking through the brochure…"` briefly, then the plain serif heading, answer (`INR 1,45,000 [1]`), `"1 source"` label, and footnote `"Fee brochure, page 1"`. Click `[1]` to open the right side panel with the fee table and soft-yellow highlight.
- **Narration:**  
  *"This assistant answers strictly from the institute's own brochures. Every answer links to its exact source — clicking the footnote opens the exact table and highlights the supporting line."*

### [0:25 – 0:38] Honest Refusal (Zero Hallucination)
- **Action:** Close the panel and click `"Do you offer coaching for CUET or SAT exams?"`. Show `"I couldn't find that in our documents. The front desk can help."` with office hours and demo contact buttons.
- **Narration:**  
  *"When a question isn't covered in the documents, it refuses clearly and hands off to the front desk — no guessing, no made-up policies."*

### [0:38 – 0:48] Session Upload & Quality Proof
- **Action:** Briefly open `"Documents searched (5) & session upload"` (showing preloaded brochures + session-only upload), then flash the `EVALUATION_REPORT.md` table (`35/35` verified cited answers, `15/15` refusals, `2/2` prompt-injection checks passed).
- **Narration:**  
  *"Visitors can test their own PDFs inside an isolated session, and quality is backed by a published 50-question evaluation — 35 of 35 cited answers, 15 of 15 correct refusals, and prompt-injection tests passed."*

### [0:48 – 0:58] Mobile View & Call to Action
- **Action:** Switch to phone viewport (~375px), tap a footnote to show the bottom slide-up source sheet with zero horizontal scrolling.
- **Narration:**  
  *"It works cleanly on phones, swaps easily to any business's documents, and keeps API keys safely on the server. Link to the code and evaluation report is below."*
