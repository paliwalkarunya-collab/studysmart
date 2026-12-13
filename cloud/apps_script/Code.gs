const GEMINI_PRIMARY_MODEL = "gemini-3.8-flash";
const GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite";
const GROQ_MODEL = "openai/gpt-oss-120b";
const SUBJECT_COLORS = ["#3B82F6", "#8B5CF6", "#10B981", "#F59E0B", "#EC4899", "#06B6D4", "#6366F1", "#14B8A6"];
const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;

function getConfig_() {
  const props = PropertiesService.getScriptProperties();
  const get = (k, d) => String(props.getProperty(k) || d || "").trim();
  const cfg = {
    supabaseUrl: get("SUPABASE_URL").replace(/\/+$/, ""),
    supabaseSecretKey: get("SUPABASE_SECRET_KEY"),
    supabaseUserId: get("SUPABASE_USER_ID"),
    geminiApiKey: get("GEMINI_API_KEY"),
    groqApiKey: get("GROQ_API_KEY"),
    telegramBotToken: get("TELEGRAM_BOT_TOKEN"),
    telegramChatId: get("TELEGRAM_CHAT_ID"),
    driveRootFolderName: get("DRIVE_ROOT_FOLDER_NAME", "StudySprint Solutions") || "StudySprint Solutions",
    maxAssignmentAgeDays: Math.max(1, parseInt(get("MAX_ASSIGNMENT_AGE_DAYS", "30"), 10) || 30),
    userContext: get("USER_CONTEXT")
  };
  if (!cfg.supabaseUrl || !cfg.supabaseSecretKey || !cfg.supabaseUserId) {
    throw new Error("Missing required Script Properties: SUPABASE_URL, SUPABASE_SECRET_KEY, SUPABASE_USER_ID.");
  }
  return cfg;
}

function supabaseRequest(path, method, payload, extraHeaders) {
  const cfg = getConfig_();
  const baseUrl = String(cfg.supabaseUrl || "").trim().replace(/\/+$/, "").replace(/\/rest\/v1$/i, "");
  const cleanPath = String(path || "").trim().replace(/^\/+/, "").replace(/^rest\/v1\/+/i, "");
  const url = baseUrl + "/rest/v1/" + cleanPath;
  const headers = Object.assign({ apikey: cfg.supabaseSecretKey, "Content-Type": "application/json" }, extraHeaders || {});
  if (!cfg.supabaseSecretKey.startsWith("sb_secret_")) headers.Authorization = "Bearer " + cfg.supabaseSecretKey;

  const opts = { method: (method || "GET").toUpperCase(), headers: headers, muteHttpExceptions: true };
  if (payload !== undefined && payload !== null && opts.method !== "GET") {
    opts.payload = typeof payload === "string" ? payload : JSON.stringify(payload);
  }

  const resp = UrlFetchApp.fetch(url, opts);
  const code = resp.getResponseCode();
  const text = resp.getContentText() || "";
  if (code >= 400) {
    Logger.log("Supabase HTTP %s on %s %s: %s", code, opts.method, url, text);
    if (code === 401 && cfg.supabaseSecretKey.startsWith("sb_secret_")) {
      Logger.log("Hint: UrlFetchApp may be blocked on sb_secret_ keys; try legacy service_role JWT if 401 persists.");
    }
    throw new Error("Supabase " + opts.method + " " + url + " failed (" + code + "): " + text.slice(0, 300));
  }
  if (!text) return null;
  try { return JSON.parse(text); } catch (e) { return text; }
}

function fetchAssignments() {
  const cfg = getConfig_();
  try {
    const items = [];
    const nowMs = Date.now();
    const tz = Session.getScriptTimeZone();
    const todayIso = Utilities.formatDate(new Date(nowMs), tz, "yyyy-MM-dd");
    const dueCutoffIso = Utilities.formatDate(new Date(nowMs - 7 * 86400000), tz, "yyyy-MM-dd");
    const ageCutoffMs = nowMs - cfg.maxAssignmentAgeDays * 86400000;
    let coursePageToken = null;

    do {
      const courseResp = Classroom.Courses.list({ courseStates: ["ACTIVE"], pageSize: 50, pageToken: coursePageToken || undefined });
      for (const course of (courseResp.courses || [])) {
        let cwPageToken = null;
        do {
          const cwResp = Classroom.Courses.CourseWork.list(course.id, { courseWorkStates: ["PUBLISHED"], pageSize: 50, pageToken: cwPageToken || undefined });
          for (const cw of (cwResp.courseWork || [])) {
            const dueDate = formatClassroomDueDate_(cw.dueDate);
            if (dueDate && dueDate < dueCutoffIso) continue;
            if (!dueDate) {
              const refMs = Date.parse(cw.creationTime || cw.updateTime || "");
              if (isFinite(refMs) && refMs < ageCutoffMs) continue;
            }
            const subResp = Classroom.Courses.CourseWork.StudentSubmissions.list(course.id, cw.id, { userId: "me" });
            const sub = (subResp.studentSubmissions || [])[0] || null;
            if (sub && (sub.state === "TURNED_IN" || sub.state === "RETURNED")) continue;

            const isMissing = Boolean((sub && sub.late) || (dueDate && dueDate < todayIso));
            items.push({
              classroom_id: "/c/" + course.id + "/a/" + cw.id,
              course_name: course.name || "Google Classroom",
              title: cw.title || "Untitled Assignment",
              description: cw.description || "",
              due_date: dueDate,
              classroom_url: cw.alternateLink || ("https://classroom.google.com/c/" + course.id + "/a/" + cw.id + "/details"),
              is_missing: isMissing,
              materials: cw.materials || []
            });
          }
          cwPageToken = cwResp.nextPageToken || null;
        } while (cwPageToken);
      }
      coursePageToken = courseResp.nextPageToken || null;
    } while (coursePageToken);

    Logger.log("Fetched %s pending assignments via Classroom API.", items.length);
    return { source: "classroom_api", items: items };
  } catch (err) {
    Logger.log("Classroom API unavailable (%s). Falling back to GmailApp...", err.message);
    return { source: "gmail_fallback", items: fetchAssignmentsFromGmail_() };
  }
}

function fetchAssignmentsFromGmail_() {
  const threads = GmailApp.search("from:no-reply@classroom.google.com newer_than:14d", 0, 40);
  const seen = {};
  const results = [];
  for (const thread of threads) {
    const msgs = thread.getMessages();
    const msg = msgs[msgs.length - 1];
    const subject = msg.getSubject() || "";
    if (!/new assignment|due|posted/i.test(subject)) continue;

    const body = msg.getPlainBody() || "";
    const urlMatch = body.match(/https:\/\/classroom\.google\.com\/[^\s)\]>"]+/i);
    const classroomUrl = urlMatch ? urlMatch[0] : "";
    const titleMatch = subject.match(/New assignment:\s*(.+)$/i);
    const title = titleMatch ? titleMatch[1].trim() : subject.replace(/^Re:\s*/i, "").trim();
    const courseMatch = body.match(/(?:Class|Course)\s*:\s*(.+)/i);
    const courseName = courseMatch ? courseMatch[1].trim().split("\n")[0] : "Google Classroom";
    const dueMatch = body.match(/Due\s*:?\s*([A-Za-z]+\s+\d{1,2}(?:,\s*\d{4})?|\d{4}-\d{2}-\d{2})/i);
    const dueDate = dueMatch ? parseLooseDate_(dueMatch[1]) : null;
    const classroomId = extractClassroomId_(classroomUrl, courseName + "|" + title);

    if (seen[classroomId]) continue;
    seen[classroomId] = true;
    results.push({
      classroom_id: classroomId,
      course_name: courseName,
      title: title,
      description: body.slice(0, 600),
      due_date: dueDate,
      classroom_url: classroomUrl,
      is_missing: false,
      materials: []
    });
  }
  Logger.log("Fetched %s assignments via Gmail fallback.", results.length);
  return results;
}

function formatClassroomDueDate_(dueObj) {
  if (!dueObj || !dueObj.year || !dueObj.month || !dueObj.day) return null;
  return dueObj.year + "-" + String(dueObj.month).padStart(2, "0") + "-" + String(dueObj.day).padStart(2, "0");
}

function parseLooseDate_(raw) {
  const dt = new Date(raw);
  return isNaN(dt.getTime()) ? null : Utilities.formatDate(dt, Session.getScriptTimeZone(), "yyyy-MM-dd");
}

function extractClassroomId_(url, fallbackSeed) {
  const m = String(url || "").match(/\/c\/([^/?#]+)\/a\/([^/?#]+)/);
  if (m) return "/c/" + m[1] + "/a/" + m[2];
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, fallbackSeed || String(Date.now()));
  return "gmail-" + digest.slice(0, 12).map(b => ((b + 256) % 256).toString(16).padStart(2, "0")).join("");
}

function collectAttachments_(materials) {
  const result = { textSnippets: [], inlineParts: [] };
  for (const mat of (materials || [])) {
    const df = mat.driveFile && mat.driveFile.driveFile ? mat.driveFile.driveFile : null;
    if (!df || !df.id) continue;
    try {
      const file = DriveApp.getFileById(df.id);
      const mime = file.getMimeType();
      if (mime === MimeType.GOOGLE_DOCS) {
        const docText = DocumentApp.openById(df.id).getBody().getText() || "";
        if (docText) result.textSnippets.push("=== Attachment: " + df.title + " ===\n" + docText.slice(0, 6000));
      } else if (mime === MimeType.PDF || mime.startsWith("image/")) {
        if (file.getSize() <= MAX_ATTACHMENT_BYTES) {
          result.inlineParts.push({ inline_data: { mime_type: mime, data: Utilities.base64Encode(file.getBlob().getBytes()) } });
        }
      }
    } catch (e) {
      Logger.log("Skipping inaccessible Drive attachment %s: %s", df.id, e.message);
    }
  }
  return result;
}

function hasGoogleFormMaterial_(assignment) {
  const urls = [assignment.description || ""];
  for (const mat of (assignment.materials || [])) {
    if (mat.form && mat.form.formUrl) urls.push(mat.form.formUrl);
    if (mat.link && mat.link.url) urls.push(mat.link.url);
  }
  return /(?:forms\.gle|docs\.google\.com\/forms)/i.test(urls.join(" "));
}

function solveAssignmentWithAI(assignment, attachments) {
  const cfg = getConfig_();
  const att = attachments || collectAttachments_(assignment.materials);
  const formNote = hasGoogleFormMaterial_(assignment)
    ? "NOTE: The questions live inside a login-protected Google Form. Provide concise reference notes, concepts, and key formulas for the topic rather than generic instructions on opening a browser."
    : "";
  const prompt = [
    formNote,
    cfg.userContext ? "Student Course Context: " + cfg.userContext : "",
    "Format rules: Put `ESTIMATED_HOURS: <number between 0.5 and 20.0>` on the VERY FIRST LINE, followed by `---` on the next line, then a crisp, actionable study/solution draft. No filler, and no raw `[ ]` checkbox syntax—use standard `-` bullet points.",
    "Include: (1) a 2-line summary, (2) step-by-step solution draft / code / study outline, and (3) a brief pre-submission checklist.",
    "",
    "Subject: " + assignment.course_name,
    "Title: " + assignment.title,
    "Due Date: " + (assignment.due_date || "No due date"),
    "Instructions:\n" + (assignment.description || "No instructions provided."),
    att.textSnippets.length ? "\n" + att.textSnippets.join("\n\n") : ""
  ].filter(Boolean).join("\n");

  let aiText = "";
  let modelUsed = "fallback_default";
  if (cfg.geminiApiKey) {
    try {
      aiText = callGemini_(cfg.geminiApiKey, GEMINI_PRIMARY_MODEL, prompt, att.inlineParts);
      modelUsed = GEMINI_PRIMARY_MODEL;
    } catch (e1) {
      Logger.log("Gemini primary failed (%s); checking fallback...", e1.message);
      if (e1.retryable) {
        try {
          aiText = callGemini_(cfg.geminiApiKey, GEMINI_FALLBACK_MODEL, prompt, att.inlineParts);
          modelUsed = GEMINI_FALLBACK_MODEL;
        } catch (e2) {
          Logger.log("Gemini fallback failed: %s", e2.message);
        }
      }
    }
  }

  if (!aiText && cfg.groqApiKey) {
    try {
      aiText = callGroq_(cfg.groqApiKey, GROQ_MODEL, prompt);
      modelUsed = GROQ_MODEL;
    } catch (e3) {
      Logger.log("Groq fallback failed: %s", e3.message);
    }
  }

  if (!aiText) {
    aiText = "ESTIMATED_HOURS: 2.0\n---\nSummary: Review the Classroom instructions and complete the deliverable.\n\nChecklist:\n- Read prompt carefully\n- Verify formatting before turning in";
  }

  const hoursMatch = aiText.match(/ESTIMATED_HOURS:\s*([0-9]+(?:\.[0-9]+)?)/i);
  let estimatedHours = hoursMatch ? parseFloat(hoursMatch[1]) : 2.0;
  if (!isFinite(estimatedHours)) estimatedHours = 2.0;
  estimatedHours = Math.round(Math.max(0.5, Math.min(20.0, estimatedHours)) * 10) / 10;

  const cleanDraft = aiText
    .replace(/^\s*ESTIMATED_HOURS:[^\n]*(?:\r?\n)?/i, "")
    .replace(/^\s*---\s*(?:\r?\n)?/, "")
    .replace(/ESTIMATED_HOURS:\s*[0-9]+(?:\.[0-9]+)?\s*(?:\r?\n)?/gi, "")
    .trim();
  const lines = cleanDraft.split("\n").map(l => l.trim()).filter(l => l && !/^#+\s/.test(l) && l !== "---");
  const summary = lines.slice(0, 2).join(" ").slice(0, 320);

  return { estimatedHours: estimatedHours, summary: summary, fullDraft: cleanDraft, modelUsed: modelUsed };
}

function callGemini_(apiKey, model, prompt, inlineParts) {
  const url = "https://generativelanguage.googleapis.com/v1beta/models/" + encodeURIComponent(model) + ":generateContent?key=" + encodeURIComponent(apiKey);
  const parts = [{ text: prompt }].concat(inlineParts || []);
  const resp = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({ contents: [{ parts: parts }] }),
    muteHttpExceptions: true
  });
  const code = resp.getResponseCode();
  const body = resp.getContentText() || "";
  if (code >= 400) {
    const err = new Error("Gemini " + model + " HTTP " + code + ": " + body.slice(0, 200));
    err.retryable = (code === 429 || code >= 500);
    throw err;
  }
  const data = JSON.parse(body);
  const partsOut = data.candidates?.[0]?.content?.parts || [];
  const text = partsOut.map(p => p.text || "").join("\n").trim();
  if (!text) {
    const err = new Error("Gemini " + model + " returned empty content.");
    err.retryable = true;
    throw err;
  }
  return text;
}

function callGroq_(apiKey, model, prompt) {
  const resp = UrlFetchApp.fetch("https://api.groq.com/openai/v1/chat/completions", {
    method: "post",
    contentType: "application/json",
    headers: { Authorization: "Bearer " + apiKey },
    payload: JSON.stringify({ model: model, messages: [{ role: "user", content: prompt }], temperature: 0.3, max_tokens: 2048 }),
    muteHttpExceptions: true
  });
  const code = resp.getResponseCode();
  const body = resp.getContentText() || "";
  if (code >= 400) throw new Error("Groq HTTP " + code + ": " + body.slice(0, 200));
  return JSON.parse(body).choices?.[0]?.message?.content || "";
}

function getOrCreateSubFolder_(rootName, subjectName) {
  const cleanSub = String(subjectName || "General").replace(/[\\/]+/g, "-").trim() || "General";
  const rootIter = DriveApp.getFoldersByName(rootName);
  const rootFolder = rootIter.hasNext() ? rootIter.next() : DriveApp.createFolder(rootName);
  const subIter = rootFolder.getFoldersByName(cleanSub);
  return subIter.hasNext() ? subIter.next() : rootFolder.createFolder(cleanSub);
}

function saveSolutionDoc_(rootName, subjectName, assignment, aiSolution) {
  const folder = getOrCreateSubFolder_(rootName, subjectName);
  const docTitle = assignment.title + " — StudySprint Draft";
  const doc = DocumentApp.create(docTitle);
  const body = doc.getBody();
  body.appendParagraph(assignment.title).setHeading(DocumentApp.ParagraphHeading.HEADING1);
  body.appendParagraph("Subject: " + subjectName);
  body.appendParagraph("Due Date: " + (assignment.due_date || "No due date"));
  body.appendParagraph("Classroom URL: " + (assignment.classroom_url || "N/A"));
  body.appendParagraph("AI Model: " + aiSolution.modelUsed + " | Estimated Hours: " + aiSolution.estimatedHours + "h");
  body.appendHorizontalRule();
  body.appendParagraph(aiSolution.fullDraft);
  doc.saveAndClose();

  DriveApp.getFileById(doc.getId()).moveTo(folder);
  return doc.getUrl();
}

function sendTelegramAlert_(cfg, assignment, docUrl) {
  if (!cfg.telegramBotToken || !cfg.telegramChatId) return;
  const text = [
    "New Classroom Assignment",
    "Subject: " + assignment.course_name,
    "Title: " + assignment.title,
    "Due: " + (assignment.due_date || "No due date"),
    assignment.classroom_url ? "Classroom: " + assignment.classroom_url : "",
    docUrl ? "Drive Draft: " + docUrl : ""
  ].filter(Boolean).join("\n");

  const resp = UrlFetchApp.fetch("https://api.telegram.org/bot" + cfg.telegramBotToken + "/sendMessage", {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({ chat_id: cfg.telegramChatId, text: text, disable_web_page_preview: true }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() >= 400) {
    Logger.log("Telegram alert failed (%s): %s", resp.getResponseCode(), resp.getContentText());
  }
}

function pickSubjectColor_(name) {
  let sum = 0;
  for (let i = 0; i < name.length; i++) sum += name.charCodeAt(i);
  return SUBJECT_COLORS[sum % SUBJECT_COLORS.length];
}

function upsertSubject_(cfg, subjectName) {
  const payload = [{
    user_id: cfg.supabaseUserId,
    name: subjectName,
    description: "Synced from Google Classroom (Apps Script)",
    color: pickSubjectColor_(subjectName),
    icon: "📘"
  }];
  const rows = supabaseRequest("subjects?on_conflict=" + encodeURIComponent("user_id,name"), "POST", payload, { Prefer: "resolution=merge-duplicates,return=representation" });
  return Array.isArray(rows) && rows.length > 0 ? rows[0] : null;
}

function runHourlySync() {
  const cfg = getConfig_();
  const fetched = fetchAssignments();
  const existingRows = supabaseRequest(
    "tasks?select=classroom_id&user_id=eq." + encodeURIComponent(cfg.supabaseUserId) + "&classroom_id=not.is.null",
    "GET"
  ) || [];
  const existingIds = new Set(existingRows.map(r => r.classroom_id).filter(Boolean));

  let added = 0;
  let skipped = 0;
  const subjectCache = {};

  for (const item of fetched.items) {
    if (existingIds.has(item.classroom_id)) {
      skipped++;
      continue;
    }

    if (!subjectCache[item.course_name]) {
      subjectCache[item.course_name] = upsertSubject_(cfg, item.course_name);
    }
    const subjectRow = subjectCache[item.course_name];
    const attachments = collectAttachments_(item.materials);
    const aiSolution = solveAssignmentWithAI(item, attachments);
    const docUrl = saveSolutionDoc_(cfg.driveRootFolderName, item.course_name, item, aiSolution);

    const taskPayload = [{
      user_id: cfg.supabaseUserId, subject_id: subjectRow ? subjectRow.id : null, subject_name: item.course_name,
      title: item.title, description: aiSolution.summary || item.description, due_date: item.due_date,
      estimated_hours: aiSolution.estimatedHours, source: "classroom", is_missing: Boolean(item.is_missing),
      classroom_id: item.classroom_id, classroom_url: item.classroom_url, solution_doc_url: docUrl
    }];
    supabaseRequest("tasks?on_conflict=" + encodeURIComponent("user_id,classroom_id"), "POST", taskPayload, { Prefer: "resolution=merge-duplicates,return=representation" });
    sendTelegramAlert_(cfg, item, docUrl);
    existingIds.add(item.classroom_id);
    added++;
  }

  supabaseRequest("classroom_sync_log", "POST", [{
    user_id: cfg.supabaseUserId,
    source: fetched.source,
    fetched_count: fetched.items.length,
    added_count: added,
    skipped_count: skipped,
    synced_at: new Date().toISOString()
  }]);

  const summary = { source: fetched.source, fetched: fetched.items.length, added: added, skipped: skipped };
  Logger.log("Sync complete: %s", JSON.stringify(summary));
  return summary;
}

function installHourlyTrigger() {
  for (const trig of ScriptApp.getProjectTriggers()) {
    if (trig.getHandlerFunction() === "runHourlySync") ScriptApp.deleteTrigger(trig);
  }
  ScriptApp.newTrigger("runHourlySync").timeBased().everyHours(1).create();
  Logger.log("Installed 1-hour trigger for runHourlySync().");
}

function testSingleRun() {
  const s = runHourlySync();
  Logger.log("testSingleRun summary => fetched: %s, added: %s, skipped: %s", s.fetched, s.added, s.skipped);
  return s;
}
