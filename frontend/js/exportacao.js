document.addEventListener("DOMContentLoaded", async () => {
    const $ = id => document.getElementById(id);
<<<<<<< HEAD
=======
    const user = window.sedaGetUser?.() || {};
    if (!["admin", "super_admin"].includes(user.role)) {
        window.location.replace("./documentos.html");
        return;
    }
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0

    const body = $("exportDocumentsBody");
    const selectAll = $("exportSelectAll");
    const downloadButton = $("exportDownloadButton");
    let documents = [];
    let visibleDocuments = [];
    let selectedIds = new Set();
    let exportFailure = "";
    const extension = filename => filename.split(".").pop().toUpperCase();
    const extractionLabel = doc => {
        if (doc.row_layout === "multiple") return "Colunas · várias linhas";
        if (doc.extraction_mode === "custom") return "Colunas definidas";
        if (doc.extraction_mode === "auto") return "Colunas sugeridas";
        return doc.extraction_method === "llm" ? "Padrão · Gemini" : "Padrão · local";
    };

    function updateOptions() {
        const selected = documents.filter(doc => selectedIds.has(doc.id));
        const allDynamic = selected.length > 0 && selected.every(doc =>
            ["custom", "auto"].includes(doc.extraction_mode)
        );
        const hasMultiRow = selected.some(doc => doc.row_layout === "multiple");
        $("exportSelectedCount").textContent =
            `${selected.length} documento${selected.length === 1 ? "" : "s"} selecionado${selected.length === 1 ? "" : "s"}`;
        const hasIncompatibleSelection = hasMultiRow && !allDynamic &&
            selected.some(doc => doc.row_layout !== "multiple");
        downloadButton.disabled = selected.length === 0 || hasIncompatibleSelection;
        $("exportDownloadLabel").textContent = selected.length === 1
            ? "Exportar planilha do documento selecionado"
            : "Exportar planilha dos documentos selecionados";
        $("exportSelectionHint").textContent = hasIncompatibleSelection
            ? "Documentos com várias linhas precisam ser exportados separadamente dos documentos padrão."
            : selected.length
                ? "A planilha será gerada no formato Excel (.xlsx), com os dados dos documentos selecionados."
                : "Marque um ou mais documentos aprovados para habilitar a exportação em Excel.";
        $("exportError").hidden = !hasIncompatibleSelection && !exportFailure;
        if (hasIncompatibleSelection) {
            $("exportError").textContent =
                "Separe os documentos com várias linhas dos documentos padrão para exportar.";
        } else if (exportFailure) {
            $("exportError").textContent = exportFailure;
        }
    }

    function render() {
        const query = $("exportSearch").value.trim().toLocaleLowerCase("pt-BR");
        const type = $("exportTypeFilter").value;
        visibleDocuments = documents.filter(doc =>
            doc.filename.toLocaleLowerCase("pt-BR").includes(query) &&
            (type === "todos" || extension(doc.filename) === type)
        );
        body.replaceChildren();
        visibleDocuments.forEach(doc => {
            const row = document.createElement("tr");
            const selectionCell = document.createElement("td");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.className = "document-selection-checkbox";
            checkbox.checked = selectedIds.has(doc.id);
            checkbox.dataset.exportId = doc.id;
            checkbox.setAttribute("aria-label", `Selecionar ${doc.filename}`);
            selectionCell.append(checkbox);
            row.append(selectionCell);
            row.classList.toggle("is-selected", checkbox.checked);

            const fileCell = document.createElement("td");
            const file = document.createElement("div");
            file.className = "file-cell";
            const icon = document.createElement("span");
            icon.className = `file-icon ${extension(doc.filename).toLowerCase()}`;
            icon.innerHTML = `<i class="bi ${extension(doc.filename) === "PDF" ? "bi-file-earmark-pdf" : "bi-file-earmark-image"}" aria-hidden="true"></i>`;
            const details = document.createElement("div");
            details.className = "file-details";
            const filename = document.createElement("strong");
            filename.textContent = doc.filename;
            details.append(filename);
            file.append(icon, details);
            fileCell.append(file);
            row.append(fileCell);

            [
                extension(doc.filename),
                sedaFormatDate(doc.uploaded_at, true),
                sedaFormatBytes(doc.size),
                extractionLabel(doc)
            ].forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.append(cell);
            });
            body.append(row);
        });

        $("exportEmptyState").hidden = visibleDocuments.length !== 0;
        $("exportEmptyTitle").textContent = documents.length
            ? "Nenhum documento corresponde à busca"
            : "Nenhum documento aprovado";
        $("exportEmptyMessage").textContent = documents.length
            ? "Tente outro nome ou formato."
            : "Aprove documentos na etapa de revisão para exportá-los.";
        $("exportTableStatus").textContent = documents.length
            ? `Exibindo ${visibleDocuments.length} de ${documents.length} documentos aprovados`
            : "";
        const selectedVisible = visibleDocuments.filter(doc => selectedIds.has(doc.id)).length;
        selectAll.checked = visibleDocuments.length > 0 &&
            selectedVisible === visibleDocuments.length;
        selectAll.indeterminate = selectedVisible > 0 &&
            selectedVisible < visibleDocuments.length;
        selectAll.disabled = visibleDocuments.length === 0;
        updateOptions();
    }

    try {
        const savedSelection = JSON.parse(
            sessionStorage.getItem("seda_export_selection") || "[]"
        );
        sessionStorage.removeItem("seda_export_selection");
        const savedIds = Array.isArray(savedSelection)
            ? savedSelection.filter(id => typeof id === "string")
            : [];
        const result = await sedaGetDocuments();
        documents = result.filter(doc => doc.status === "approved");
        const approvedIds = new Set(documents.map(doc => doc.id));
        selectedIds = new Set(savedIds.filter(id => approvedIds.has(id)));
        render();
    } catch (error) {
        $("exportTableStatus").textContent = "Não foi possível carregar os documentos.";
        sedaShowPageError(error.message);
    }

    $("exportSearch").addEventListener("input", render);
    $("exportTypeFilter").addEventListener("change", render);
    body.addEventListener("click", event => {
        if (event.target.closest("input, button, a")) return;
        const row = event.target.closest("tr");
        const checkbox = row?.querySelector("[data-export-id]");
        if (!checkbox) return;
        checkbox.checked = !checkbox.checked;
        checkbox.dispatchEvent(new Event("change", { bubbles: true }));
    });
    body.addEventListener("change", event => {
        const checkbox = event.target.closest("[data-export-id]");
        if (!checkbox) return;
        if (checkbox.checked) selectedIds.add(checkbox.dataset.exportId);
        else selectedIds.delete(checkbox.dataset.exportId);
        exportFailure = "";
        render();
    });
    selectAll.addEventListener("change", () => {
        visibleDocuments.forEach(doc => {
            if (selectAll.checked) selectedIds.add(doc.id);
            else selectedIds.delete(doc.id);
        });
        exportFailure = "";
        render();
    });
    downloadButton.addEventListener("click", async () => {
        const selected = documents.filter(doc => selectedIds.has(doc.id));
        if (!selected.length) return;
        if (
            selected.some(doc => doc.row_layout === "multiple") &&
            selected.some(doc => !["custom", "auto"].includes(doc.extraction_mode))
        ) {
            $("exportError").textContent =
                "Exporte separadamente os documentos com várias linhas e os documentos padrão.";
            $("exportError").hidden = false;
            return;
        }
        downloadButton.disabled = true;
        $("exportDownloadLabel").textContent = "Preparando arquivo...";
        $("exportError").hidden = true;
        exportFailure = "";
        try {
            await sedaExportDocuments(
                selected.map(doc => doc.id),
                "approved",
                "xlsx"
            );
            sedaToast?.(
                `${selected.length} documento(s) exportado(s) em Excel.`,
                "success"
            );
        } catch (error) {
            exportFailure = error.message;
        } finally {
            updateOptions();
        }
    });
});
