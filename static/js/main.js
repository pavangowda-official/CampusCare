document.addEventListener("DOMContentLoaded", () => {
  // Mobile sidebar drawer
  const menuBtn = document.getElementById("mobileMenuBtn");
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebarBackdrop");

  if (menuBtn && sidebar && backdrop) {
    const toggleSidebar = () => {
      sidebar.classList.toggle("open");
      backdrop.classList.toggle("open");
    };
    menuBtn.addEventListener("click", toggleSidebar);
    backdrop.addEventListener("click", toggleSidebar);
  }

  // Notification dropdown toggle & instant AJAX read/delete actions
  const notifBtn = document.getElementById("notifToggleBtn");
  const notifDropdown = document.getElementById("notifDropdown");
  const csrfTokenGlobal = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  function updateUnreadBadges(newCount) {
    const dot = document.getElementById("topbarNotifCount");
    const dropBadge = document.getElementById("dropdownUnreadBadge");
    const centerCount = document.getElementById("centerUnreadCount");
    if (dot) {
      dot.textContent = String(newCount);
      dot.style.display = newCount > 0 ? "flex" : "none";
    }
    if (dropBadge) {
      if (newCount > 0) dropBadge.textContent = `${newCount} new`;
      else dropBadge.remove();
    }
    if (centerCount) {
      centerCount.textContent = String(newCount);
    }
  }

  if (notifBtn && notifDropdown) {
    notifBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = notifDropdown.classList.toggle("open");
      notifBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
    });
    document.addEventListener("click", (e) => {
      if (!notifDropdown.contains(e.target) && !notifBtn.contains(e.target)) {
        notifDropdown.classList.remove("open");
        notifBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  document.getElementById("dropdownMarkAllBtn")?.addEventListener("click", async () => {
    try {
      const res = await fetch("/api/notifications/read-all", {
        method: "POST",
        headers: { "X-CSRFToken": csrfTokenGlobal, "X-Requested-With": "XMLHttpRequest" },
      });
      if (!res.ok) return;
      document.querySelectorAll(".notif-drop-card.unread, .notif-card.unread").forEach((el) => {
        el.classList.remove("unread");
        el.querySelector(".notif-unread-dot")?.remove();
      });
      document.getElementById("dropdownMarkAllBtn")?.remove();
      updateUnreadBadges(0);
    } catch (_) {}
  });

  document.querySelectorAll("[data-ajax-read]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      const id = btn.getAttribute("data-ajax-read");
      try {
        const res = await fetch(`/api/notifications/${id}/read`, {
          method: "POST",
          headers: { "X-CSRFToken": csrfTokenGlobal, "X-Requested-With": "XMLHttpRequest" },
        });
        if (!res.ok) return;
        const data = await res.json();
        const card = btn.closest(".notif-card");
        card?.classList.remove("unread");
        card?.querySelector(".notif-unread-dot")?.remove();
        btn.closest("form")?.remove();
        updateUnreadBadges(data.unread_count);
      } catch (_) {}
    });
  });

  document.querySelectorAll("[data-ajax-delete]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      const id = btn.getAttribute("data-ajax-delete");
      try {
        const res = await fetch(`/api/notifications/${id}/delete`, {
          method: "POST",
          headers: { "X-CSRFToken": csrfTokenGlobal, "X-Requested-With": "XMLHttpRequest" },
        });
        if (!res.ok) return;
        const data = await res.json();
        btn.closest(".notif-card")?.remove();
        updateUnreadBadges(data.unread_count);
        const list = document.getElementById("notifCenterList");
        if (list && list.children.length === 0) {
          window.location.reload();
        }
      } catch (_) {}
    });
  });

  // Optional Browser Push Notifications (with explicit user permission)
  const pushBtn = document.getElementById("browserPushToggleBtn");
  const PUSH_KEY = "campuscare_browser_push";
  const SEEN_KEY = "campuscare_seen_notif_id";

  function syncPushBtn() {
    if (!pushBtn) return;
    if (!("Notification" in window)) {
      pushBtn.style.display = "none";
      return;
    }
    const enabled = localStorage.getItem(PUSH_KEY) === "1" && Notification.permission === "granted";
    pushBtn.textContent = enabled ? "Browser Alerts: ON" : "Enable Browser Alerts";
  }

  if (pushBtn) {
    syncPushBtn();
    pushBtn.addEventListener("click", async () => {
      if (!("Notification" in window)) return;
      if (localStorage.getItem(PUSH_KEY) === "1") {
        localStorage.removeItem(PUSH_KEY);
        syncPushBtn();
        return;
      }
      const perm = await Notification.requestPermission();
      if (perm === "granted") {
        localStorage.setItem(PUSH_KEY, "1");
        new Notification("CampusCare Alerts Enabled", {
          body: "You will receive browser alerts for new complaint updates.",
        });
      }
      syncPushBtn();
    });
  }

  // Poll unread notifications gently when browser push alerts are enabled
  if ("Notification" in window && localStorage.getItem(PUSH_KEY) === "1" && Notification.permission === "granted") {
    setInterval(async () => {
      try {
        const res = await fetch("/api/notifications?limit=3");
        if (!res.ok) return;
        const data = await res.json();
        updateUnreadBadges(data.unread_count);
        const latest = (data.notifications || []).find((n) => !n.is_read);
        if (latest) {
          const lastSeen = Number(localStorage.getItem(SEEN_KEY) || 0);
          if (latest.id > lastSeen) {
            localStorage.setItem(SEEN_KEY, String(latest.id));
            new Notification(latest.title, { body: latest.message });
          }
        }
      } catch (_) {}
    }, 30000);
  }

  // Auto-dismiss flash alerts
  document.querySelectorAll("[data-dismiss-alert]").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.closest(".alert")?.remove();
    });
  });

  // Command Dark / Light Mode toggle (persisted)
  const themeBtn = document.getElementById("themeToggleBtn");
  const savedTheme = localStorage.getItem("campuscare_theme");
  if (savedTheme === "dark") {
    document.documentElement.setAttribute("data-theme", "dark");
  }
  themeBtn?.addEventListener("click", () => {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    if (isDark) {
      document.documentElement.removeAttribute("data-theme");
      localStorage.setItem("campuscare_theme", "light");
    } else {
      document.documentElement.setAttribute("data-theme", "dark");
      localStorage.setItem("campuscare_theme", "dark");
    }
  });

  // 3D Interactive Card Tilt Effect on stat cards & [data-tilt-3d]
  document.querySelectorAll(".stat-card, [data-tilt-3d]").forEach((card) => {
    card.addEventListener("mousemove", (e) => {
      const rect = card.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width - 0.5;
      const y = (e.clientY - rect.top) / rect.height - 0.5;
      card.style.transform = `perspective(900px) rotateX(${(-y * 6).toFixed(2)}deg) rotateY(${(x * 6).toFixed(2)}deg) translateY(-2px)`;
    });
    card.addEventListener("mouseleave", () => {
      card.style.transform = "";
    });
  });

  // Copy Ticket ID helper
  document.querySelectorAll("[data-copy-text]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const val = btn.getAttribute("data-copy-text") || "";
      try {
        await navigator.clipboard.writeText(val);
        const orig = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = orig; }, 1600);
      } catch (_) {}
    });
  });

  // Complaint Form: Image Preview + Live AI Category/Priority & Duplicate Check
  const complaintForm = document.getElementById("complaintForm");
  if (complaintForm) {
    const titleInput = document.getElementById("title");
    const descInput = document.getElementById("description");
    const categorySelect = document.getElementById("category");
    const locationSelect = document.getElementById("location");
    const prioritySelect = document.getElementById("priority");
    const aiPanel = document.getElementById("aiInsightBody");
    const dupPanel = document.getElementById("duplicateWarningBox");
    const applyAiBtn = document.getElementById("applyAiSuggestionBtn");
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

    let latestSuggestion = null;
    let debounceTimer = null;

    const runAnalysis = async () => {
      const title = titleInput?.value.trim() || "";
      const description = descInput?.value.trim() || "";
      if (title.length < 4 && description.length < 10) return;

      try {
        const res = await fetch("/api/analyze-complaint", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({
            title,
            description,
            category: categorySelect?.value || "",
            location: locationSelect?.value || "",
          }),
        });
        if (!res.ok) return;
        const data = await res.json();
        latestSuggestion = data.analysis;

        if (aiPanel && data.analysis) {
          const a = data.analysis;
          aiPanel.innerHTML = `
            <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
              <span class="badge" style="background:rgba(34,211,238,0.2);color:#22D3EE;">Category: ${escapeHtml(a.suggested_category)}</span>
              <span class="badge" style="background:rgba(255,255,255,0.14);color:#FFFFFF;">Priority: ${escapeHtml(a.suggested_priority)}</span>
              <span class="badge" style="background:rgba(16,185,129,0.2);color:#6EE7B7;">${a.confidence}% match</span>
            </div>
            <p style="margin:0;font-size:0.82rem;color:#CBD5E1;">${escapeHtml(a.priority_reason)}</p>
          `;
          if (applyAiBtn) applyAiBtn.style.display = "inline-flex";
        }

        if (dupPanel) {
          if (data.duplicates && data.duplicates.length > 0) {
            const listHtml = data.duplicates
              .map(
                (d) => `<li style="margin-bottom:4px;">
                  <strong>${escapeHtml(d.ticket_code)}</strong> — ${escapeHtml(d.title)}
                  <span style="opacity:0.8;">(${escapeHtml(d.status)} · ${d.similarity}% similar)</span>
                </li>`
              )
              .join("");
            dupPanel.innerHTML = `
              <div style="font-weight:700;margin-bottom:6px;">Potential Similar Active Reports Detected</div>
              <ul style="margin:0;padding-left:18px;font-size:0.82rem;">${listHtml}</ul>
            `;
            dupPanel.style.display = "block";
          } else {
            dupPanel.style.display = "none";
          }
        }
      } catch (err) {
        console.debug("Analysis check skipped", err);
      }
    };

    const scheduleAnalysis = () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(runAnalysis, 420);
    };

    titleInput?.addEventListener("input", scheduleAnalysis);
    descInput?.addEventListener("input", scheduleAnalysis);
    categorySelect?.addEventListener("change", scheduleAnalysis);
    locationSelect?.addEventListener("change", scheduleAnalysis);

    applyAiBtn?.addEventListener("click", () => {
      if (!latestSuggestion) return;
      if (categorySelect) categorySelect.value = latestSuggestion.suggested_category;
      if (prioritySelect) prioritySelect.value = latestSuggestion.suggested_priority;
    });

    // Camera Capture + Gallery/File Upload Preview, Validation & Retake/Remove
    const fileInput = document.getElementById("image");
    const cameraInput = document.getElementById("cameraCaptureInput");
    const takePhotoBtn = document.getElementById("takePhotoBtn");
    const chooseGalleryBtn = document.getElementById("chooseGalleryBtn");
    const dropzone = document.getElementById("uploadDropzone");
    const previewWrap = document.getElementById("imagePreviewWrap");
    const previewImg = document.getElementById("imagePreview");
    const pdfBadge = document.getElementById("pdfPreviewBadge");
    const fileNameLabel = document.getElementById("selectedFileName");
    const uploadErrBox = document.getElementById("clientUploadError");
    const retakeBtn = document.getElementById("retakePhotoBtn");
    const replaceBtn = document.getElementById("replaceFileBtn");
    const removeBtn = document.getElementById("removeFileBtn");

    // Desktop Webcam Modal Elements
    const webcamModal = document.getElementById("webcamModal");
    const webcamVideo = document.getElementById("webcamVideo");
    const webcamCanvas = document.getElementById("webcamCanvas");
    const webcamErrorMsg = document.getElementById("webcamErrorMsg");
    const captureWebcamBtn = document.getElementById("captureWebcamBtn");
    const closeWebcamBtn = document.getElementById("closeWebcamBtn");
    const webcamFallbackBtn = document.getElementById("webcamFallbackFileBtn");

    let activeStream = null;
    let lastSourceWasCamera = false;
    const MAX_BYTES = 5 * 1024 * 1024;
    const ALLOWED_EXTS = new Set(["png", "jpg", "jpeg", "webp", "gif", "pdf"]);

    function showUploadError(msg) {
      if (!uploadErrBox) return;
      uploadErrBox.textContent = msg;
      uploadErrBox.style.display = msg ? "block" : "none";
    }

    function clearSelectedFile() {
      if (fileInput) fileInput.value = "";
      if (cameraInput) cameraInput.value = "";
      if (fileNameLabel) fileNameLabel.textContent = "No file selected";
      if (previewWrap) previewWrap.style.display = "none";
      if (previewImg) {
        previewImg.src = "";
        previewImg.style.display = "none";
      }
      if (pdfBadge) pdfBadge.style.display = "none";
    }

    function handleSelectedFile(file, fromCamera) {
      showUploadError("");
      if (!file) return;

      const ext = file.name.includes(".") ? file.name.split(".").pop().toLowerCase() : "";
      if (!ALLOWED_EXTS.has(ext)) {
        clearSelectedFile();
        showUploadError(`Unsupported file '.${ext}'. Allowed formats: JPG, JPEG, PNG, WEBP, GIF, PDF.`);
        return;
      }
      if (file.size > MAX_BYTES) {
        clearSelectedFile();
        showUploadError("File exceeds the 5 MB size limit. Please choose or capture a smaller image.");
        return;
      }

      lastSourceWasCamera = Boolean(fromCamera);
      if (retakeBtn) retakeBtn.style.display = lastSourceWasCamera ? "inline-flex" : "none";
      if (fileNameLabel) {
        const kb = (file.size / 1024).toFixed(1);
        fileNameLabel.textContent = `${file.name} (${kb} KB)`;
      }

      if (ext === "pdf" || file.type === "application/pdf") {
        if (previewImg) previewImg.style.display = "none";
        if (pdfBadge) {
          pdfBadge.textContent = `PDF Ready: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
          pdfBadge.style.display = "block";
        }
        if (previewWrap) previewWrap.style.display = "block";
      } else if (previewWrap && previewImg) {
        if (pdfBadge) pdfBadge.style.display = "none";
        const reader = new FileReader();
        reader.onload = (ev) => {
          previewImg.src = ev.target?.result || "";
          previewImg.style.display = "block";
          previewWrap.style.display = "block";
        };
        reader.readAsDataURL(file);
      }
    }

    function assignFileToFormInput(file) {
      if (!fileInput || !file) return;
      const dt = new DataTransfer();
      dt.items.add(file);
      fileInput.files = dt.files;
      handleSelectedFile(file, true);
    }

    function stopWebcam() {
      if (activeStream) {
        activeStream.getTracks().forEach((t) => t.stop());
        activeStream = null;
      }
      if (webcamVideo) webcamVideo.srcObject = null;
      if (webcamModal) {
        webcamModal.style.display = "none";
        webcamModal.setAttribute("aria-hidden", "true");
      }
    }

    async function openCameraFlow() {
      showUploadError("");
      const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
      if (isMobile && cameraInput) {
        cameraInput.click();
        return;
      }

      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia && webcamModal && webcamVideo) {
        try {
          if (webcamErrorMsg) webcamErrorMsg.style.display = "none";
          activeStream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: "environment" },
            audio: false,
          });
          webcamVideo.srcObject = activeStream;
          webcamModal.style.display = "flex";
          webcamModal.setAttribute("aria-hidden", "false");
          return;
        } catch (err) {
          if (webcamErrorMsg) {
            webcamErrorMsg.textContent = "Camera unavailable or permission denied. Opening file picker...";
            webcamErrorMsg.style.display = "block";
          }
        }
      }
      cameraInput?.click();
    }

    takePhotoBtn?.addEventListener("click", openCameraFlow);
    retakeBtn?.addEventListener("click", openCameraFlow);
    chooseGalleryBtn?.addEventListener("click", () => fileInput?.click());
    replaceBtn?.addEventListener("click", () => fileInput?.click());
    removeBtn?.addEventListener("click", () => {
      showUploadError("");
      clearSelectedFile();
    });

    closeWebcamBtn?.addEventListener("click", stopWebcam);
    webcamFallbackBtn?.addEventListener("click", () => {
      stopWebcam();
      fileInput?.click();
    });
    captureWebcamBtn?.addEventListener("click", () => {
      if (!webcamVideo || !webcamCanvas) return;
      const w = webcamVideo.videoWidth || 1280;
      const h = webcamVideo.videoHeight || 720;
      webcamCanvas.width = w;
      webcamCanvas.height = h;
      const ctx = webcamCanvas.getContext("2d");
      ctx.drawImage(webcamVideo, 0, 0, w, h);
      webcamCanvas.toBlob(
        (blob) => {
          stopWebcam();
          if (!blob) return;
          const file = new File([blob], `campuscare_capture_${Date.now()}.jpg`, { type: "image/jpeg" });
          assignFileToFormInput(file);
        },
        "image/jpeg",
        0.9
      );
    });

    cameraInput?.addEventListener("change", () => {
      const file = cameraInput.files?.[0];
      if (!file) return;
      assignFileToFormInput(file);
    });

    if (dropzone && fileInput) {
      dropzone.addEventListener("click", () => fileInput.click());
      dropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
      dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
      dropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        if (e.dataTransfer?.files?.length) {
          const dt = new DataTransfer();
          dt.items.add(e.dataTransfer.files[0]);
          fileInput.files = dt.files;
          handleSelectedFile(fileInput.files[0], false);
        }
      });

      fileInput.addEventListener("change", () => {
        const file = fileInput.files?.[0];
        if (!file) return;
        handleSelectedFile(file, false);
      });
    }
  }
});

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
