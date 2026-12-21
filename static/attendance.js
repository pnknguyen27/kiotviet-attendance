const form = document.querySelector("#report-form");
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const start = document.querySelector("#start");
const end = document.querySelector("#end");
const first = start.value;
const today = end.max;
const button = document.querySelector("#submit");
const error = document.querySelector("#form-error");
const tag = document.querySelector("#status-tag");
const message = document.querySelector("#status-message");
const loading = document.querySelector("#loading");
const result = document.querySelector("#result");
const password = document.querySelector("#password");
const togglePassword = document.querySelector("#toggle-password");
const emailForm = document.querySelector("#email-form");
const emailStatus = document.querySelector("#email-status");
const emailButton = document.querySelector("#email-submit");
let currentReportId = null;
const formatDate = value => value.split("-").reverse().join("/");
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

document.querySelector("#today-label").textContent = formatDate(today);

function selectedMode() {
  return form.elements.mode.value;
}

function updateRange() {
  const mode = selectedMode();
  const custom = mode === "custom";
  document.querySelector("#custom-fields").hidden = !custom;
  start.required = custom;
  end.required = custom;
  const from = mode === "today" ? today : mode === "manual" ? first : start.value;
  const to = mode === "custom" ? end.value : today;
  document.querySelector("#range-text").textContent = from === to
    ? formatDate(from) : `${formatDate(from)} – ${formatDate(to)}`;
}

form.querySelectorAll('input[name="mode"], input[type="date"]').forEach(input => {
  input.addEventListener("change", updateRange);
});
updateRange();

togglePassword.addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  togglePassword.textContent = show ? "Ẩn" : "Hiện";
  togglePassword.setAttribute("aria-label", show ? "Ẩn mật khẩu" : "Hiện mật khẩu");
});

function setState(state, text) {
  tag.dataset.state = state;
  tag.textContent = {running: "Đang xử lý", done: "Hoàn tất", error: "Lỗi"}[state] || "Sẵn sàng";
  message.textContent = text;
  loading.hidden = state !== "running";
  result.hidden = state !== "done";
  button.disabled = state === "running";
}

async function poll(id) {
  while (true) {
    let response;
    try {
      response = await fetch(`/api/reports/${encodeURIComponent(id)}`, {cache: "no-store"});
    } catch {
      setState("running", "Đang kết nối lại để nhận tiến độ…");
      await pause(4000);
      continue;
    }
    const job = await response.json();
    if (!response.ok) throw new Error(job.error || "Không thể kiểm tra báo cáo.");
    setState(job.state, job.message);
    if (job.state === "done") {
      currentReportId = id;
      document.querySelector("#summary").textContent = job.summary;
      document.querySelector("#download").href = `/api/reports/${encodeURIComponent(id)}/download`;
      return;
    }
    if (job.state === "error") return;
    await pause(2000);
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  error.textContent = "";
  if (selectedMode() === "custom" && start.value > end.value) {
    error.textContent = "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.";
    return;
  }
  setState("running", "Đang gửi yêu cầu…");
  currentReportId = null;
  emailForm.reset();
  emailStatus.textContent = "";
  const payload = Object.fromEntries(new FormData(form));
  password.value = "";
  password.type = "password";
  togglePassword.textContent = "Hiện";
  togglePassword.setAttribute("aria-label", "Hiện mật khẩu");
  try {
    const response = await fetch("/api/reports", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
      body: JSON.stringify(payload)
    });
    delete payload.password;
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không thể tạo báo cáo.");
    await poll(data.id);
  } catch (err) {
    delete payload.password;
    setState("error", err.message || "Có lỗi kết nối. Hãy thử lại.");
  }
});

emailForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (!currentReportId) return;
  emailButton.disabled = true;
  emailStatus.dataset.state = "running";
  emailStatus.textContent = "Đang gửi Excel…";
  try {
    const response = await fetch(`/api/reports/${encodeURIComponent(currentReportId)}/email`, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
      body: JSON.stringify({email: document.querySelector("#recipient").value})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không thể gửi email.");
    emailStatus.dataset.state = "done";
    emailStatus.textContent = data.message;
    emailForm.reset();
  } catch (err) {
    emailStatus.dataset.state = "error";
    emailStatus.textContent = err.message || "Có lỗi kết nối.";
  } finally {
    emailButton.disabled = false;
  }
});

window.addEventListener("pagehide", () => {
  password.value = "";
});

async function resumeReport() {
  button.disabled = true;
  try {
    const response = await fetch("/api/reports/current", {cache: "no-store"});
    if (!response.ok) throw new Error("Không thể kiểm tra báo cáo.");
    const data = await response.json();
    if (data.id) await poll(data.id);
    else button.disabled = false;
  } catch (err) {
    setState("error", err.message || "Không thể kết nối máy chủ.");
  }
}

resumeReport();
