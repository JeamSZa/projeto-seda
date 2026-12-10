document.addEventListener("DOMContentLoaded", () => {
    const $ = id => document.getElementById(id);
    const user = window.sedaGetUser?.() || {};
    const canManage = ["admin", "super_admin"].includes(user.role);
<<<<<<< HEAD
    const canDeleteDocuments = canManage || user.role === "user";
    const canExportDocuments = canManage || user.role === "user";
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    const fileInput = $("fileInput");
    const uploadZone = $("uploadZone");
    const tableBody = $("documentsTableBody");
    const searchInput = $("searchInput");
    const statusFilter = $("statusFilter");
    const typeFilter = $("typeFilter");
    const uploadFeedback = $("uploadFeedback");
    const emptyState = $("emptyState");
    const selectAllApproved = $("selectAllApproved");
    const exportSelectedButton = $("exportSelectedButton");
    const extractionModeOptions = [
        ...document.querySelectorAll('input[name="extractionMode"]')
    ];
    const pendingUploadFiles = $("pendingUploadFiles");
    const pendingUploadList = $("pendingUploadList");
    const processFilesButton = $("processFilesButton");
    const previewModalElement = $("previewModal");
    const previewModal = new bootstrap.Modal(previewModalElement);
    const pdfPreview = $("pdfPreview");
    const imagePreview = $("imagePreview");
    const customColumnsGroup = $("customColumnsGroup");
    const rowLayoutGroup = $("rowLayoutGroup");
    const cameraInput = $("cameraInput");
    const templateSelect = $("templateSelect");
    const uploadProgress = $("uploadProgress");
    const uploadProgressBar = $("uploadProgressBar");
    const uploadProgressTrack = $("uploadProgressTrack");
<<<<<<< HEAD
    $("exportSelectedButton").hidden = !canExportDocuments;
    $("selectAllHeader").hidden = !canExportDocuments;
=======
    $("exportSelectedButton").hidden = !canManage;
    $("selectAllHeader").hidden = !canManage;
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    $("saveTemplateButton").hidden = !canManage;
    $("deleteTemplateButton").hidden = !canManage;
    const ACCEPTED_TYPES = [
        "application/pdf",
        "image/jpeg",
        "image/png",
        "image/webp"
    ];
    let templates = [];
    let isUploading = false;
    let documents = [];
    let visibleDocuments = [];
    let selectedDocumentIds = new Set();
    let pendingFiles = [];

    function notify(message, type = "info") {
        window.sedaToast?.(message, type);
    }

    function updateUploadProgress(completed, total, filename = "") {
        const percent = total ? Math.round((completed / total) * 100) : 0;
        uploadProgress.hidden = false;
        uploadProgressBar.style.width = `${percent}%`;
        uploadProgressTrack.setAttribute("aria-valuenow", String(percent));
        $("uploadProgressValue").textContent = `${percent}%`;
        $("uploadProgressLabel").textContent = filename
            ? `Processando ${completed} de ${total}: ${filename}`
            : `${completed} de ${total} arquivos processados`;
    }

    async function retryExtraction(doc) {
        const type = doc.document_type || "generico";
        const extractionMode = ["custom", "auto"].includes(doc.extraction_mode)
            ? doc.extraction_mode
            : "standard";
        const extractionOptions = {
            extraction_mode: extractionMode,
            requested_columns: extractionMode === "custom" &&
                Array.isArray(doc.requested_columns)
                ? doc.requested_columns
                : [],
            row_layout: extractionMode === "standard"
                ? "single"
                : doc.row_layout || "single"
        };
        try {
            const updated = await sedaReextractDocument(
                doc.id,
                type,
                $("confirmFreeTierPrivacy").checked,
                extractionOptions
            );
            notify(
                Array.isArray(updated.warnings)
                    ? updated.warnings.join(" ")
                    : "Nova tentativa de extração iniciada.",
                "success"
            );
            await loadDocuments();
        } catch (error) {
            sedaShowPageError(error.message);
        }
    }

    async function retryLocalExtraction(doc) {
        const type = doc.document_type || "generico";
        try {
            const updated = await sedaReextractDocument(
                doc.id,
                type,
                false,
                { use_local_fallback: true }
            );
            notify(
                Array.isArray(updated.warnings) && updated.warnings.length
                    ? updated.warnings.join(" ")
                    : "Extração local concluída. Abra o documento para revisar os dados.",
                "success"
            );
            await loadDocuments();
        } catch (error) {
            sedaShowPageError(error.message);
        }
    }

    function showFeedback(message, type) {
        uploadFeedback.textContent = message;
        uploadFeedback.className = `upload-feedback show ${type}`;
    }

    function getExtension(filename) {
        return filename.split(".").pop().toUpperCase();
    }

    function getFileIcon(type) {
        return type === "PDF"
            ? "bi-file-earmark-pdf"
            : "bi-file-earmark-image";
    }

    function getStatusClass(status) {
        return ({
            approved: "processed",
            review: "pending",
            rejected: "error",
            erro_extracao: "error",
            error: "error"
        })[status] || "pending";
    }

    function getExtractionRequest() {
        const mode = extractionModeOptions.find(option => option.checked)?.value
            || "standard";
        const requestedColumns = mode === "custom"
            ? $("requestedColumns").value
                .split(/\r?\n/)
                .map(column => column.trim())
                .filter(Boolean)
            : [];
        if (mode === "custom") {
            if (!requestedColumns.length) {
                throw new Error("Informe ao menos uma coluna, uma por linha.");
            }
            if (requestedColumns.length > 20) {
                throw new Error("Informe no máximo 20 colunas.");
            }
            if (requestedColumns.some(column => column.length > 100)) {
                throw new Error("Cada nome de coluna pode ter até 100 caracteres.");
            }
            if (
                new Set(requestedColumns.map(column => column.toLocaleLowerCase("pt-BR")))
                    .size !== requestedColumns.length
            ) {
                throw new Error("Os nomes das colunas precisam ser únicos.");
            }
        }
        const rowLayout = mode === "standard"
            ? "single"
            : document.querySelector('input[name="rowLayout"]:checked')?.value
                || "single";
        return {
            mode,
            requestedColumns,
            rowLayout,
            pdfPassword: $("pdfPassword").value
        };
    }

    function readColumnsFromTextarea() {
        return $("requestedColumns").value
            .split(/\r?\n/)
            .map(column => column.trim())
            .filter(Boolean);
    }

    function renderTemplates(selectedId = "") {
        templateSelect.replaceChildren(new Option("Modelos salvos…", ""));
        templates.forEach(template => {
            const layout = template.row_layout === "multiple"
                ? " · várias linhas"
                : "";
            templateSelect.append(new Option(
                `${template.name} (${template.columns.length} col.${layout})`,
                template.id
            ));
        });
        templateSelect.value = templates.some(item => item.id === selectedId)
            ? selectedId
            : "";
        $("deleteTemplateButton").disabled = !templateSelect.value;
    }

    async function loadTemplates(selectedId = "") {
        try {
            templates = await sedaGetTemplates();
            renderTemplates(selectedId);
        } catch (error) {
            templates = [];
            renderTemplates();
            notify(`Não foi possível carregar os modelos de colunas: ${error.message}`, "error");
        }
    }

    function applyTemplate(template) {
        $("requestedColumns").value = template.columns.join("\n");
        const layoutRadio = document.querySelector(
            `input[name="rowLayout"][value="${template.row_layout}"]`
        );
        if (layoutRadio) layoutRadio.checked = true;
        showFeedback(
            `Modelo "${template.name}" aplicado. Você pode ajustar as colunas antes de extrair.`,
            "info"
        );
    }

    async function saveCurrentTemplate() {
        const columns = readColumnsFromTextarea();
        if (!columns.length) {
            showFeedback("Escreva ao menos uma coluna antes de salvar o modelo.", "error");
            return;
        }
        const current = templates.find(item => item.id === templateSelect.value);
        const name = window.prompt(
            "Nome do modelo (use o mesmo nome para atualizar um existente):",
            current?.name || ""
        );
        if (!name || !name.trim()) return;
        const rowLayout = document.querySelector(
            'input[name="rowLayout"]:checked'
        )?.value || "single";
        try {
            const saved = await sedaSaveTemplate(name.trim(), columns, rowLayout);
            await loadTemplates(saved.id);
            showFeedback(`Modelo "${saved.name}" salvo.`, "success");
        } catch (error) {
            showFeedback(error.message, "error");
        }
    }

    async function deleteSelectedTemplate() {
        const template = templates.find(item => item.id === templateSelect.value);
        if (!template) return;
        if (!window.confirm(`Excluir o modelo "${template.name}"?`)) return;
        try {
            await sedaDeleteTemplate(template.id);
            await loadTemplates();
            showFeedback(`Modelo "${template.name}" excluído.`, "info");
        } catch (error) {
            showFeedback(error.message, "error");
        }
    }

    function renderPendingFiles() {
        pendingUploadList.replaceChildren();
        pendingFiles.forEach((file, index) => {
            const item = document.createElement("li");
            const details = document.createElement("span");
            details.className = "pending-upload-file-details";
            const name = document.createElement("strong");
            name.textContent = file.name;
            const size = document.createElement("small");
            size.textContent = sedaFormatBytes(file.size);
            details.append(name, size);

            const removeButton = document.createElement("button");
            removeButton.type = "button";
            removeButton.className = "pending-upload-remove";
            removeButton.dataset.removeUploadIndex = String(index);
            removeButton.setAttribute("aria-label", `Remover ${file.name}`);
            removeButton.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
            item.append(details, removeButton);
            pendingUploadList.append(item);
        });

        pendingUploadFiles.hidden = pendingFiles.length === 0;
        $("pendingUploadCount").textContent = pendingFiles.length === 1
            ? "1 arquivo"
            : `${pendingFiles.length} arquivos`;
        processFilesButton.disabled = isUploading || pendingFiles.length === 0;
        $("processFilesLabel").textContent = pendingFiles.length
            ? `Extrair ${pendingFiles.length} ${pendingFiles.length === 1 ? "arquivo" : "arquivos"}`
            : "Extrair dados";
    }

    function stageFiles(files) {
        if (isUploading) return;
        const accepted = [];
        const rejected = [];
        for (const file of Array.from(files)) {
            if (!ACCEPTED_TYPES.includes(file.type)) {
                rejected.push(`${file.name}: formato não permitido (use PDF, JPG, PNG ou WebP).`);
            } else if (!file.size || file.size > 10 * 1024 * 1024) {
                rejected.push(`${file.name}: o arquivo precisa ter até 10 MB.`);
            } else {
                accepted.push(file);
            }
        }

        pendingFiles.push(...accepted);
        fileInput.value = "";
        renderPendingFiles();
        updateUploadProgress(filesToProcess.length, filesToProcess.length);
        const messages = [];
        if (accepted.length) {
            messages.push(`${accepted.length} arquivo(s) pronto(s). Configure a extração e inicie o processamento.`);
        }
        if (rejected.length) messages.push(rejected.join(" "));
        if (messages.length) {
            showFeedback(messages.join(" "), rejected.length ? "error" : "info");
        }
    }

    function createAction(icon, title, action, id, destructive = false) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `file-action ${destructive ? "delete" : ""}`;
        button.title = title;
        button.setAttribute("aria-label", title);
        button.dataset.action = action;
        button.dataset.id = id;
        const glyph = document.createElement("i");
        glyph.className = `bi ${icon}`;
        button.appendChild(glyph);
        return button;
    }

    function updateBatchExportControls() {
        const approvedIds = new Set(
            documents
                .filter(doc => doc.status === "approved")
                .map(doc => doc.id)
        );
        selectedDocumentIds = new Set(
            [...selectedDocumentIds].filter(id => approvedIds.has(id))
        );
        const visibleApproved = visibleDocuments.filter(
            doc => doc.status === "approved"
        );
        const selectedVisible = visibleApproved.filter(
            doc => selectedDocumentIds.has(doc.id)
        );
        selectAllApproved.disabled = visibleApproved.length === 0;
        selectAllApproved.checked = visibleApproved.length > 0 &&
            selectedVisible.length === visibleApproved.length;
        selectAllApproved.indeterminate = selectedVisible.length > 0 &&
            selectedVisible.length < visibleApproved.length;
        $("selectedDocumentCount").textContent = String(selectedDocumentIds.size);
        exportSelectedButton.disabled = selectedDocumentIds.size === 0;
    }

    function renderDocuments() {
        const search = searchInput.value.trim().toLocaleLowerCase("pt-BR");
        const selectedStatus = statusFilter.value;
        const selectedType = typeFilter.value;
        const filtered = documents.filter(doc => (
            doc.filename.toLocaleLowerCase("pt-BR").includes(search) &&
            (selectedStatus === "todos" || doc.status === selectedStatus) &&
            (selectedType === "todos" || getExtension(doc.filename) === selectedType)
        ));

        visibleDocuments = filtered;
        tableBody.replaceChildren();
        filtered.forEach(doc => {
            const row = document.createElement("tr");
            const selectionCell = document.createElement("td");
            selectionCell.className = "document-selection-cell";
<<<<<<< HEAD
            selectionCell.hidden = !canExportDocuments;
=======
            selectionCell.hidden = !canManage;
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
            const selection = document.createElement("input");
            selection.type = "checkbox";
            selection.className = "document-selection-checkbox";
            selection.dataset.selectDocument = "true";
            selection.dataset.id = doc.id;
            selection.checked = selectedDocumentIds.has(doc.id);
            selection.disabled = doc.status !== "approved";
            if (selection.disabled) {
                selection.title = "Aprove o documento para incluí-lo na exportação.";
            }
            selection.setAttribute(
                "aria-label",
                `Selecionar ${doc.filename} para exportação`
            );
            selectionCell.append(selection);
            row.appendChild(selectionCell);

            const fileCell = document.createElement("td");
            const fileContainer = document.createElement("div");
            fileContainer.className = "file-cell";

            const icon = document.createElement("div");
            icon.className = `file-icon ${getExtension(doc.filename).toLowerCase()}`;
            const glyph = document.createElement("i");
            glyph.className = `bi ${getFileIcon(getExtension(doc.filename))}`;
            icon.appendChild(glyph);

            const details = document.createElement("div");
            details.className = "file-details";
            const name = document.createElement("strong");
            name.textContent = doc.filename;
            const description = document.createElement("span");
            description.textContent = doc.ocr_error || (
                doc.extraction_source === "local_fallback"
                    ? "Extração local após indisponibilidade do Gemini"
                    :
                doc.row_layout === "multiple"
                    ? `Gemini — ${doc.extraction_mode === "auto" ? "colunas sugeridas" : "colunas definidas"}, várias linhas; revise a tabela`
                    : doc.extraction_mode === "custom"
                    ? "Gemini — colunas definidas por você; revise os valores"
                    : doc.extraction_mode === "auto"
                        ? "Gemini — colunas sugeridas pela IA; revise os valores"
                        : doc.extraction_method === "llm"
                            ? "Extração Gemini — revise os campos"
                            : "Extração local — revise os campos"
            );
            details.append(name, description);
            if (doc.fallback_reason) {
                const fallback = document.createElement("span");
                fallback.className = "document-fallback-warning";
                fallback.textContent = doc.fallback_reason;
                details.appendChild(fallback);
            }
            fileContainer.append(icon, details);
            fileCell.appendChild(fileContainer);
            row.appendChild(fileCell);

            for (const value of [
                getExtension(doc.filename),
                sedaFormatDate(doc.uploaded_at, true),
                sedaFormatBytes(doc.size)
            ]) {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.appendChild(cell);
            }

            const statusCell = document.createElement("td");
            const status = document.createElement("span");
            status.className = `file-status ${getStatusClass(doc.status)}`;
            status.textContent = sedaStatusLabel(doc.status);
            statusCell.appendChild(status);
            row.appendChild(statusCell);

            const actionsCell = document.createElement("td");
            actionsCell.className = "text-end";
            const actions = document.createElement("div");
            actions.className = "file-actions";
            actions.append(
                createAction("bi-eye", "Visualizar documento", "preview", doc.id),
                createAction("bi-pencil", "Conferir documento", "review", doc.id)
            );
            if (doc.status === "erro_extracao" && canManage) {
                actions.append(
                    createAction("bi-arrow-repeat", "Tentar novamente", "reextract", doc.id)
                );
                actions.append(createAction(
                    "bi-cpu",
                    "Extrair localmente, sem enviar o arquivo ao Gemini",
                    "local-extraction",
                    doc.id
                ));
            }
<<<<<<< HEAD
            if (canDeleteDocuments) {
                const deleteAction = createAction(
=======
            if (canManage) {
                actions.append(createAction(
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
                    "bi-trash",
                    "Excluir documento",
                    "delete",
                    doc.id,
                    true
<<<<<<< HEAD
                );
                if (user.role === "user") {
                    deleteAction.classList.add("user-delete");
                    const label = document.createElement("span");
                    label.textContent = "Excluir";
                    deleteAction.append(label);
                }
                actions.append(deleteAction);
=======
                ));
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
            }
            actionsCell.appendChild(actions);
            row.appendChild(actionsCell);
            tableBody.appendChild(row);
        });

        emptyState.hidden = filtered.length !== 0;
        $("tableCounter").textContent =
            `Exibindo ${filtered.length} de ${documents.length} documentos`;
        updateBatchExportControls();
    }

    async function loadDocuments() {
        try {
            documents = await sedaGetDocuments();
            $("menuDocumentCount").textContent = String(documents.length);
            const pending = documents.filter(doc => doc.status === "review").length;
            sedaSetUnreadNotifications(pending);
            renderDocuments();
        } catch (error) {
            showFeedback(error.message, "error");
            $("tableCounter").textContent = "Não foi possível carregar os documentos.";
        }
    }

    async function processPendingFiles() {
        if (isUploading || pendingFiles.length === 0) return;
        let extraction;
        try {
            extraction = getExtractionRequest();
        } catch (error) {
            showFeedback(error.message, "error");
            return;
        }

        const filesToProcess = [...pendingFiles];
        isUploading = true;
        $("selectFileButton").disabled = true;
        $("topUploadButton").disabled = true;
        let uploaded = 0;
        const extractionWarnings = [];
        const failedFiles = [];
        let savedExtractionFailures = 0;
        const confirmFreeTierPrivacy = $("confirmFreeTierPrivacy").checked;
        renderPendingFiles();
        uploadProgress.hidden = false;
        updateUploadProgress(0, filesToProcess.length);
        for (const [index, file] of filesToProcess.entries()) {
            updateUploadProgress(index, filesToProcess.length, file.name);
            showFeedback(
                `Processando arquivo ${index + 1} de ${filesToProcess.length}: ${file.name}`,
                "info"
            );
            try {
                const result = await sedaUploadDocument(
                    file,
                    confirmFreeTierPrivacy,
                    extraction
                );
                uploaded += 1;
                if (result.ocr_error) {
                    extractionWarnings.push(`${file.name}: ${result.ocr_error}`);
                }
                const warnings = Array.isArray(result.warnings)
                    ? result.warnings
                    : typeof result.warnings === "string"
                        ? [result.warnings]
                        : [];
                if (warnings.length) {
                    extractionWarnings.push(...warnings.map(
                        warning => `${file.name}: ${warning}`
                    ));
                }
                if (
                    result.extraction_source === "local_fallback" &&
                    result.fallback_reason &&
                    !warnings.includes(result.fallback_reason)
                ) {
                    extractionWarnings.push(`${file.name}: ${result.fallback_reason}`);
                }
            } catch (error) {
                const detail = error.payload?.detail;
                const savedWithExtractionError = detail &&
                    typeof detail === "object" &&
                    detail.status === "erro_extracao" &&
                    typeof detail.document_id === "string";
                if (savedWithExtractionError) {
                    savedExtractionFailures += 1;
                } else {
                    failedFiles.push(file);
                }
                extractionWarnings.push(`${file.name}: ${error.message}`);
            }
            updateUploadProgress(index + 1, filesToProcess.length);
        }

        pendingFiles = failedFiles;
        await loadDocuments();
        isUploading = false;
        $("selectFileButton").disabled = false;
        $("topUploadButton").disabled = false;
        renderPendingFiles();
        if (uploaded && !failedFiles.length) {
            showFeedback(
                extractionWarnings.length
                    ? `${uploaded} arquivo(s) salvo(s). ${extractionWarnings.join(" ")}`
                    : `${uploaded} arquivo(s) enviado(s) e processado(s) pela API.`,
                extractionWarnings.length ? "info" : "success"
            );
            notify("Upload concluído.", "processing");
        } else if (uploaded) {
            showFeedback(
                `${uploaded} arquivo(s) enviados.` +
                (savedExtractionFailures
                    ? ` ${savedExtractionFailures} arquivo(s) foram salvos com erro de extração e aparecem na lista para nova tentativa.`
                    : "") +
                (failedFiles.length
                    ? ` ${failedFiles.length} arquivo(s) com falha de conexão permanecem selecionados para tentar novamente.`
                    : "") +
                ` ${extractionWarnings.join(" ")}`,
                "error"
            );
        } else {
            showFeedback(
                savedExtractionFailures
                    ? `${savedExtractionFailures} arquivo(s) foram salvos com falha de extração e aparecem na lista para nova tentativa. ${extractionWarnings.join(" ")}`
                    : extractionWarnings.join(" ") || "Não foi possível processar os arquivos selecionados.",
                "error"
            );
        }
    }

    async function openPreview(doc) {
        $("previewFileName").textContent = doc.filename;
        sedaReleaseBlobFromElement(pdfPreview);
        sedaReleaseBlobFromElement(imagePreview);
        pdfPreview.hidden = true;
        imagePreview.hidden = true;
        const previewId = (openPreview.requestId || 0) + 1;
        openPreview.requestId = previewId;
        const target = doc.content_type === "application/pdf"
            ? pdfPreview
            : imagePreview;
        target.hidden = false;
        try {
            const blob = await sedaFetchBlob(sedaFileUrl(doc.id));
            if (openPreview.requestId !== previewId) return;
            const objectUrl = URL.createObjectURL(blob);
            target.dataset.objectUrl = objectUrl;
            target.src = objectUrl;
        } catch (error) {
            sedaShowPageError(error.message);
        }
        previewModal.show();
    }

    async function deleteDocument(doc) {
        if (!confirm(`Deseja realmente excluir "${doc.filename}" e o arquivo original?`)) {
            return;
        }
        try {
            await sedaRequest(`/documents/${encodeURIComponent(doc.id)}`, {
                method: "DELETE"
            });
            notify("Documento e arquivos associados excluídos.");
            await loadDocuments();
        } catch (error) {
            sedaShowPageError(error.message);
        }
    }

    tableBody.addEventListener("click", async event => {
        const button = event.target.closest("[data-action]");
        if (!button) return;
        const doc = documents.find(item => item.id === button.dataset.id);
        if (!doc) return;

        switch (button.dataset.action) {
            case "preview":
                openPreview(doc);
                break;
            case "review":
                window.location.href = `./conferencia.html?id=${encodeURIComponent(doc.id)}`;
                break;
            case "delete":
                deleteDocument(doc);
                break;
            case "reextract":
                retryExtraction(doc);
                break;
            case "local-extraction":
                retryLocalExtraction(doc);
                break;
        }
    });

    tableBody.addEventListener("change", event => {
        const checkbox = event.target.closest("[data-select-document]");
        if (!checkbox) return;
        const doc = documents.find(item => item.id === checkbox.dataset.id);
        if (!doc || doc.status !== "approved") return;
        if (checkbox.checked) {
            selectedDocumentIds.add(doc.id);
        } else {
            selectedDocumentIds.delete(doc.id);
        }
        updateBatchExportControls();
    });

    selectAllApproved.addEventListener("change", () => {
        visibleDocuments
            .filter(doc => doc.status === "approved")
            .forEach(doc => {
                if (selectAllApproved.checked) {
                    selectedDocumentIds.add(doc.id);
                } else {
                    selectedDocumentIds.delete(doc.id);
                }
            });
        renderDocuments();
    });

    exportSelectedButton.addEventListener("click", () => {
        const selectedIds = [...selectedDocumentIds];
        if (!selectedIds.length) {
            updateBatchExportControls();
            return;
        }
        sessionStorage.setItem("seda_export_selection", JSON.stringify(selectedIds));
        window.location.href = "./exportacao.html";
    });
    $("selectFileButton").addEventListener("click", () => fileInput.click());
    $("topUploadButton").addEventListener("click", () => fileInput.click());
    $("cameraButton").addEventListener("click", () => cameraInput.click());
    cameraInput.addEventListener("change", () => {
        if (cameraInput.files.length) stageFiles(cameraInput.files);
        cameraInput.value = "";
    });
    extractionModeOptions.forEach(option => option.addEventListener("change", () => {
        const mode = extractionModeOptions.find(item => item.checked)?.value;
        customColumnsGroup.hidden = mode !== "custom";
        rowLayoutGroup.hidden = mode === "standard";
    }));
    templateSelect.addEventListener("change", () => {
        const template = templates.find(item => item.id === templateSelect.value);
        $("deleteTemplateButton").disabled = !template;
        if (template) applyTemplate(template);
    });
    $("saveTemplateButton").addEventListener("click", saveCurrentTemplate);
    $("deleteTemplateButton").addEventListener("click", deleteSelectedTemplate);
    pendingUploadList.addEventListener("click", event => {
        const button = event.target.closest("[data-remove-upload-index]");
        if (!button) return;
        const index = Number(button.dataset.removeUploadIndex);
        if (!Number.isInteger(index) || index < 0 || index >= pendingFiles.length) return;
        pendingFiles.splice(index, 1);
        renderPendingFiles();
        if (pendingFiles.length) {
            showFeedback(
                `${pendingFiles.length} arquivo(s) pronto(s). Configure a extração e inicie o processamento.`,
                "info"
            );
        } else {
            uploadFeedback.textContent = "";
            uploadFeedback.className = "upload-feedback";
        }
    });
    processFilesButton.addEventListener("click", processPendingFiles);
    fileInput.addEventListener("change", () => {
        if (fileInput.files.length) stageFiles(fileInput.files);
    });
    searchInput.addEventListener("input", renderDocuments);
    statusFilter.addEventListener("change", renderDocuments);
    typeFilter.addEventListener("change", renderDocuments);
    ["dragenter", "dragover"].forEach(name => uploadZone.addEventListener(name, event => {
        event.preventDefault();
        uploadZone.classList.add("drag-over");
    }));
    ["dragleave", "drop"].forEach(name => uploadZone.addEventListener(name, event => {
        event.preventDefault();
        uploadZone.classList.remove("drag-over");
    }));
    uploadZone.addEventListener("drop", event => {
        if (event.dataTransfer.files.length) stageFiles(event.dataTransfer.files);
    });

    previewModalElement.addEventListener("hidden.bs.modal", () => {
        pdfPreview.removeAttribute("src");
        imagePreview.removeAttribute("src");
        pdfPreview.hidden = true;
        imagePreview.hidden = true;
    });

    loadTemplates();
    loadDocuments();
});
