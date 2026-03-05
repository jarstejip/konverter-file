/* ═══════════════════════════════
   KonverterX – Main JavaScript
   ═══════════════════════════════ */

"use strict";

// ─── State ───────────────────────────────────────────────────────
let currentMode = "pdf2docx"; // 'pdf2docx' | 'docx2pdf'
let selectedFile = null;

// ─── Mode Switching ───────────────────────────────────────────────
function setMode(mode) {
  currentMode = mode;
  selectedFile = null;

  // Tab UI
  document
    .querySelectorAll(".mode-tab")
    .forEach((t) => t.classList.remove("active"));
  document.getElementById(`tab-${mode}`).classList.add("active");

  // File input accept + hint
  const acceptHint = document.getElementById("acceptHint");
  const fileInput = document.getElementById("fileInput");
  if (mode === "pdf2docx") {
    fileInput.accept = ".pdf";
    acceptHint.textContent = "PDF";
  } else {
    fileInput.accept = ".docx";
    acceptHint.textContent = "DOCX";
  }

  // Reset UI
  resetUI();
}

// ─── File Selection ───────────────────────────────────────────────
function handleFileSelect(e) {
  const file = e.target.files[0];
  if (file) validateAndSetFile(file);
}

function handleDrop(e) {
  e.preventDefault();
  document.getElementById("dropZone").classList.remove("dragover");
  const file = e.dataTransfer.files[0];
  if (file) validateAndSetFile(file);
}

function handleDragOver(e) {
  e.preventDefault();
  document.getElementById("dropZone").classList.add("dragover");
}

function handleDragLeave(e) {
  document.getElementById("dropZone").classList.remove("dragover");
}

function validateAndSetFile(file) {
  hideError();
  hideResult();

  const MAX_SIZE = 20 * 1024 * 1024; // 20 MB
  const extMap = { pdf2docx: "pdf", docx2pdf: "docx" };
  const expected = extMap[currentMode];
  const ext = file.name.split(".").pop().toLowerCase();

  if (ext !== expected) {
    showError(
      `Mode ${currentMode === "pdf2docx" ? "PDF → DOCX" : "DOCX → PDF"} membutuhkan file .${expected.toUpperCase()}.`,
    );
    return;
  }
  if (file.size > MAX_SIZE) {
    showError("Ukuran file melebihi batas maksimum 20 MB.");
    return;
  }
  if (file.size === 0) {
    showError("File kosong, silakan pilih file yang valid.");
    return;
  }

  selectedFile = file;
  showFilePreview(file);
  document.getElementById("convertBtn").disabled = false;
}

function showFilePreview(file) {
  document.getElementById("dropZone").classList.add("hidden");
  document.getElementById("filePreview").classList.remove("hidden");

  const ext = file.name.split(".").pop().toLowerCase();
  document.getElementById("previewIcon").textContent =
    ext === "pdf" ? "📄" : "📝";
  document.getElementById("previewName").textContent = file.name;
  document.getElementById("previewSize").textContent = formatBytes(file.size);
}

function removeFile() {
  selectedFile = null;
  document.getElementById("fileInput").value = "";
  document.getElementById("dropZone").classList.remove("hidden");
  document.getElementById("filePreview").classList.add("hidden");
  document.getElementById("convertBtn").disabled = true;
  hideResult();
  hideError();
}

// ─── Conversion ───────────────────────────────────────────────────
async function startConvert() {
  if (!selectedFile) return;

  // UI: loading state
  setLoading(true);
  hideResult();
  hideError();

  const formData = new FormData();
  formData.append("file", selectedFile);
  formData.append("mode", currentMode);

  // Animate progress bar
  animateProgress();

  try {
    const res = await fetch("/convert", { method: "POST", body: formData });
    const data = await res.json();

    if (!res.ok || data.error) {
      throw new Error(data.error || `Server error ${res.status}`);
    }

    // Success
    finishProgress();
    setTimeout(() => {
      setLoading(false);
      showResult(data);
    }, 300);
  } catch (err) {
    setLoading(false);
    resetProgress();
    showError(err.message || "Koneksi ke server gagal. Coba lagi.");
    console.error("[KonverterX]", err);
  }
}

// ─── Progress Helpers ─────────────────────────────────────────────
let progressTimer = null;
let progressVal = 0;

function animateProgress() {
  const fill = document.getElementById("progressFill");
  const label = document.getElementById("progressLabel");
  const wrap = document.getElementById("progressWrap");
  wrap.classList.remove("hidden");
  progressVal = 0;
  fill.style.width = "0%";

  const msgs = [
    "Mengunggah file…",
    "Memvalidasi…",
    "Mengkonversi…",
    "Merapikan hasil…",
    "Hampir selesai…",
  ];
  let mi = 0;

  progressTimer = setInterval(() => {
    progressVal = Math.min(progressVal + Math.random() * 8, 90);
    fill.style.width = progressVal + "%";
    label.textContent = msgs[Math.min(mi, msgs.length - 1)];
    if (progressVal > mi * 18) mi++;
  }, 350);
}

function finishProgress() {
  clearInterval(progressTimer);
  const fill = document.getElementById("progressFill");
  document.getElementById("progressLabel").textContent = "✅ Selesai!";
  fill.style.width = "100%";
}

function resetProgress() {
  clearInterval(progressTimer);
  document.getElementById("progressWrap").classList.add("hidden");
  document.getElementById("progressFill").style.width = "0%";
}

// ─── UI Helpers ──────────────────────────────────────────────────
function setLoading(on) {
  const btn = document.getElementById("convertBtn");
  const btnText = document.getElementById("btnText");
  btn.disabled = on;
  if (on) {
    btnText.textContent = "Mengkonversi…";
    btn.querySelector(".btn-icon").textContent = "⏳";
  } else {
    btnText.textContent = "Konversi Sekarang";
    btn.querySelector(".btn-icon").textContent = "⚡";
    btn.disabled = !selectedFile;
  }
}

function showResult(data) {
  resetProgress();
  const resultBox = document.getElementById("resultBox");
  const meta = document.getElementById("resultMeta");
  const dlBtn = document.getElementById("downloadBtn");

  const outName =
    data.output_ext === "pdf"
      ? "konverterx_output.pdf"
      : "konverterx_output.docx";

  meta.textContent = `${data.original_name} → ${outName} · ${formatBytes(data.size)} · ${data.elapsed}s`;
  dlBtn.href = `/download/${data.download_id}`;
  dlBtn.setAttribute("download", outName);

  resultBox.classList.remove("hidden");

  // Update button icon
  document.getElementById("convertBtn").querySelector(".btn-icon").textContent =
    "✅";
}

function showError(msg) {
  document.getElementById("errorMsg").textContent = msg;
  document.getElementById("errorBox").classList.remove("hidden");
}

function hideError() {
  document.getElementById("errorBox").classList.add("hidden");
}

function hideResult() {
  document.getElementById("resultBox").classList.add("hidden");
  resetProgress();
}

function resetUI() {
  removeFile();
  hideError();
  hideResult();
}

function formatBytes(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(2) + " MB";
}

// ─── Navbar scroll effect ─────────────────────────────────────────
window.addEventListener("scroll", () => {
  document
    .getElementById("navbar")
    .classList.toggle("scrolled", window.scrollY > 20);
});

// ─── Animated background particles ─────────────────────────────────
(function spawnParticles() {
  const container = document.getElementById("bgParticles");
  const colors = ["#7c3aed", "#2d98da", "#ff4757", "#a78bfa", "#45aaf2"];

  function spawn() {
    const p = document.createElement("div");
    const size = Math.random() * 6 + 3;
    p.className = "particle";
    p.style.cssText = `
      left: ${Math.random() * 100}%;
      width: ${size}px; height: ${size}px;
      background: ${colors[Math.floor(Math.random() * colors.length)]};
      animation-duration: ${Math.random() * 14 + 10}s;
      animation-delay: ${Math.random() * -20}s;
      filter: blur(${size > 7 ? 2 : 1}px);
    `;
    container.appendChild(p);
    // Remove after animation completes
    setTimeout(() => p.remove(), 25000);
  }

  // Initial burst
  for (let i = 0; i < 20; i++) spawn();
  // Continuous spawn
  setInterval(spawn, 1200);
})();

// ─── Keyboard accessibility for drop zone ────────────────────────
document.getElementById("dropZone").addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    document.getElementById("fileInput").click();
  }
});

// ─── Scroll reveal for section cards ─────────────────────────────
const observer = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.style.opacity = "1";
        entry.target.style.transform = "translateY(0)";
        observer.unobserve(entry.target);
      }
    });
  },
  { threshold: 0.12 },
);

document
  .querySelectorAll(".step-card, .feature-card, .faq-item")
  .forEach((el, i) => {
    el.style.opacity = "0";
    el.style.transform = "translateY(28px)";
    el.style.transition = `opacity .5s ${i * 0.07}s ease, transform .5s ${i * 0.07}s ease`;
    observer.observe(el);
  });
