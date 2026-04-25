document.addEventListener("DOMContentLoaded", function () {
  const input = document.getElementById("pdfInput");
  const dropZone = document.getElementById("dropZone");
  const uploadTitle = document.getElementById("uploadTitle");
  const uploadHint = document.getElementById("uploadHint");
  const uploadMeta = document.getElementById("uploadMeta");
  const fileName = document.getElementById("fileName");
  const fileSize = document.getElementById("fileSize");
  const submitBtn = document.getElementById("submitBtn");
  const uploadForm = document.getElementById("uploadForm");
  const deleteModal = document.getElementById("deleteModal");
  const modalFileName = document.getElementById("modalFileName");
  const deleteForm = document.getElementById("deleteForm");

  function resetUploadZone() {
    if (!uploadTitle || !uploadHint || !uploadMeta || !fileName || !fileSize || !submitBtn) {
      return;
    }

    uploadTitle.textContent = "Glissez votre PDF ici ou cliquez pour sélectionner";
    uploadHint.textContent = "Taille max : 16 Mo — Fichiers PDF uniquement";
    fileName.textContent = "";
    fileSize.textContent = "";
    uploadMeta.classList.add("d-none");
    submitBtn.disabled = true;
  }

  function showSelectedFile(file) {
    if (!uploadTitle || !uploadHint || !uploadMeta || !fileName || !fileSize || !submitBtn) {
      return;
    }

    fileName.textContent = file.name;
    fileSize.textContent = (file.size / 1024 / 1024).toFixed(2) + " Mo";
    uploadTitle.textContent = "Fichier prêt pour extraction";
    uploadHint.textContent = "Vous pouvez lancer l'extraction.";
    uploadMeta.classList.remove("d-none");
    submitBtn.disabled = false;
  }

  if (dropZone && input) {
    dropZone.addEventListener("click", function () {
      input.click();
    });

    dropZone.addEventListener("dragover", function (e) {
      e.preventDefault();
      dropZone.style.background = "#e8f1fb";
    });

    dropZone.addEventListener("dragleave", function () {
      dropZone.style.background = "";
    });

    dropZone.addEventListener("drop", function (e) {
      e.preventDefault();
      dropZone.style.background = "";
      const file = e.dataTransfer.files[0];
      if (file && file.type === "application/pdf") {
        const dt = new DataTransfer();
        dt.items.add(file);
        input.files = dt.files;
        input.dispatchEvent(new Event("change"));
      } else {
        resetUploadZone();
      }
    });
  }

  if (input) {
    input.addEventListener("change", function () {
      if (this.files.length) {
        showSelectedFile(this.files[0]);
      } else {
        resetUploadZone();
      }
    });
  }

  if (uploadForm && submitBtn) {
    uploadForm.addEventListener("submit", function () {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Extraction en cours...';
    });
  }

  if (deleteModal && modalFileName && deleteForm) {
    deleteModal.addEventListener("show.bs.modal", function (e) {
      const btn = e.relatedTarget;
      modalFileName.textContent = btn.dataset.name;
      deleteForm.action = "/delete/" + btn.dataset.id;
    });
  }
});
