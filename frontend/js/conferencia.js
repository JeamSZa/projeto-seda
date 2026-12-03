document.addEventListener("DOMContentLoaded", () => {
    const $ = id => document.getElementById(id);
    const LOW_CONFIDENCE_THRESHOLD = 0.8;
    const select = $("documentSelect");
    const form = $("conferenceForm");
    const fieldsContainer = $("dynamicFields");
    const documentTypeSelect = $("documentTypeSelect");
    const reextractButton = $("reextractDocumentButton");
    const pdfPreview = $("pdfPreview");
    const imagePreview = $("imagePreview");
    const placeholder = $("documentPlaceholder");
    const previewTransform = $("previewTransform");
    const toast = new bootstrap.Toast($("appToast"), { delay: 3500 });
    const rejectModal = new bootstrap.Modal($("rejectModal"));
    const resultModal = new bootstrap.Modal($("resultModal"));
    let documents = [];
    let documentTypes = [];
    let currentDocument = null;
    let zoom = 1;
    let localPreviewUrl = null;
    let documentLoadId = 0;

    $("currentDate").textContent = new Date().toLocaleDateString("pt-BR", {
        day: "2-digit",
        month: "long",
        year: "numeric"
    });

    function notify(message) {
        $("toastMessage").textContent = message;
        toast.show();
    }

    function updateStatus(status) {
        const labels = {
            review: "Aguardando revisão",
            approved: "Documento aprovado",
            rejected: "Documento rejeitado",
            error: "Erro no processamento"
        };
        const colors = {
            review: ["#a4770d", "#fff5d9"],
            approved: ["#21875c", "#e8f6ee"],
            rejected: ["#dc5555", "#fff0f0"],
            error: ["#dc5555", "#fff0f0"]
        };
        const [color, background] = colors[status] || colors.review;
        const statusElement = $("documentStatus");
        const dot = document.createElement("span");
        dot.className = "status-dot";
        dot.style.backgroundColor = color;
        statusElement.replaceChildren(dot, document.createTextNode(labels[status] || labels.review));
        statusElement.style.color = color;
        statusElement.style.backgroundColor = background;
    }

    function setFormEnabled(enabled) {
        const canEdit = Boolean(
            enabled &&
            currentDocument &&
            currentDocument.status === "review" &&
            documentTypeSelect.value === currentDocument.document_type
        );
        const canChooseType = Boolean(
            enabled &&
            currentDocument &&
            currentDocument.status === "review" &&
            documentTypes.length > 0
        );
        fieldsContainer.querySelectorAll("input, textarea, button").forEach(control => {
            control.disabled = !canEdit || control.dataset.readonly === "true";
        });
        $("rejectButton").disabled = !canEdit;
        documentTypeSelect.disabled = !canChooseType;
        reextractButton.disabled = !canChooseType ||
            documentTypeSelect.value === currentDocument.document_type;
        $("confirmFreeTierPrivacy").disabled = reextractButton.disabled;
        updateApprovalReviewStatus(canEdit);
    }

    function isLowConfidence(confidence) {
        return typeof confidence === "number" &&
            Number.isFinite(confidence) &&
            confidence < LOW_CONFIDENCE_THRESHOLD;
    }

    function hasUnreviewedLowConfidenceFields() {
        return [...fieldsContainer.querySelectorAll(
            '.dynamic-field[data-review-required="true"]'
        )].some(container =>
            container.dataset.edited !== "true" &&
            !container.querySelector("[data-review-confirm]")?.checked
        );
    }

    function updateApprovalReviewStatus(canEdit = Boolean(
        currentDocument &&
        currentDocument.status === "review" &&
        documentTypeSelect.value === currentDocument.document_type
    )) {
        const hasUnreviewedFields = hasUnreviewedLowConfidenceFields();
        $("approveButton").disabled = !canEdit || hasUnreviewedFields;
        $("approvalReviewStatus").hidden = !canEdit || !hasUnreviewedFields;
    }

    function markFieldEdited(container) {
        if (container?.dataset.reviewRequired !== "true") return;
        container.dataset.edited = "true";
        updateApprovalReviewStatus();
    }

    function isPopulated(value) {
        if (Array.isArray(value)) {
            return value.some(row => row && typeof row === "object"
                ? Object.values(row).some(item => isPopulated(item))
                : isPopulated(row));
        }
        return value !== null && value !== undefined && String(value).trim() !== "";
    }

    function typeDefinition(documentType) {
        return documentTypes.find(type => type.key === documentType);
    }

    function appendTableRow(body, columns, values = {}) {
        const row = document.createElement("tr");
        columns.forEach(column => {
            const cell = document.createElement("td");
            const input = document.createElement("input");
            input.type = "text";
            input.className = "form-control";
            input.dataset.tableColumn = column.key;
            input.value = values[column.key] ?? "";
            input.setAttribute("aria-label", column.label);
            cell.append(input);
            row.append(cell);
        });

        const actionCell = document.createElement("td");
        const removeButton = document.createElement("button");
        removeButton.type = "button";
        removeButton.className = "table-row-action";
        removeButton.dataset.tableAction = "remove-row";
        removeButton.textContent = "Remover";
        actionCell.append(removeButton);
        row.append(actionCell);
        body.append(row);
    }

    function renderField(field, definition) {
        const lowConfidence = isLowConfidence(field.confidence);
        const container = document.createElement("div");
        container.className = lowConfidence
            ? "extracted-field dynamic-field low-confidence-field"
            : "extracted-field dynamic-field";
        container.dataset.fieldKey = field.key;
        container.dataset.fieldType = definition?.type || "text";
        container.dataset.reviewRequired = String(lowConfidence);
        container.dataset.edited = "false";

        const heading = document.createElement("div");
        heading.className = "field-heading";
        const label = document.createElement("label");
        label.textContent = field.label || definition?.label || field.key;
        heading.append(label);
        if (typeof field.confidence === "number" && Number.isFinite(field.confidence)) {
            const confidencePercent = (field.confidence * 100).toLocaleString(
                "pt-BR",
                { maximumFractionDigits: 1 }
            );
            const confidenceBadge = document.createElement("span");
            confidenceBadge.className = lowConfidence
                ? "confidence low"
                : "confidence high";
            confidenceBadge.textContent = lowConfidence
                ? `Revisar · ${confidencePercent}%`
                : `Confiança ${confidencePercent}%`;
            heading.append(confidenceBadge);
        }
        container.append(heading);

        if (definition?.type === "table" || Array.isArray(field.value)) {
            container.dataset.fieldType = "table";
            const columns = definition?.columns || Object.keys(field.value[0] || {})
                .map(key => ({ key, label: key }));
            const wrapper = document.createElement("div");
            wrapper.className = "dynamic-table-wrapper";
            const table = document.createElement("table");
            table.className = "dynamic-table";
            const head = document.createElement("thead");
            const headRow = document.createElement("tr");
            columns.forEach(column => {
                const cell = document.createElement("th");
                cell.textContent = column.label;
                headRow.append(cell);
            });
            const actionHeading = document.createElement("th");
            actionHeading.textContent = "Ações";
            headRow.append(actionHeading);
            head.append(headRow);
            const body = document.createElement("tbody");
            (Array.isArray(field.value) ? field.value : []).forEach(row => {
                appendTableRow(body, columns, row);
            });
            table.append(head, body);
            wrapper.append(table);
            container.append(wrapper);

            const addButton = document.createElement("button");
            addButton.type = "button";
            addButton.className = "table-add-row";
            addButton.dataset.tableAction = "add-row";
            addButton.textContent = "Adicionar linha";
            addButton.dataset.columns = JSON.stringify(columns);
            container.append(addButton);
        } else {
            const value = typeof field.value === "string"
                ? field.value
                : field.value == null ? "" : JSON.stringify(field.value);
            const inputId = `field-${field.key}`;
            label.htmlFor = inputId;
            const input = definition?.type === "textarea" ||
                field.key === "texto_bruto" ||
                value.length > 120
                ? document.createElement("textarea")
                : document.createElement("input");
            if (input.tagName === "INPUT") input.type = "text";
            input.id = inputId;
            input.className = "form-control";
            input.dataset.fieldValue = "true";
            input.value = value;
            if (field.key === "texto_bruto") {
                input.readOnly = true;
                input.dataset.readonly = "true";
                input.placeholder = "Texto integral não armazenado nesta extração.";
            }
            container.append(input);
        }

        if (typeof field.source_snippet === "string" && field.source_snippet.trim()) {
            const snippet = document.createElement("small");
            snippet.className = "source-snippet";
            const snippetLabel = document.createElement("strong");
            snippetLabel.textContent = "Trecho de origem: ";
            snippet.append(snippetLabel, document.createTextNode(field.source_snippet));
            container.append(snippet);
        }

        if (lowConfidence) {
            const reviewControl = document.createElement("div");
            reviewControl.className = "low-confidence-review";
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.id = `confirm-review-${field.key}`;
            checkbox.dataset.reviewConfirm = "true";
            const checkboxLabel = document.createElement("label");
            checkboxLabel.htmlFor = checkbox.id;
            checkboxLabel.textContent = "Confirmo que conferi este campo.";
            reviewControl.append(checkbox, checkboxLabel);
            container.append(reviewControl);
        }

        fieldsContainer.append(container);
    }

    function renderFields(doc) {
        fieldsContainer.replaceChildren();
        const definition = typeDefinition(doc?.document_type);
        const definitions = new Map(
            (definition?.fields || []).map(field => [field.key, field])
        );
        [...(doc?.fields || [])]
            .sort((left, right) =>
                Number(isLowConfidence(right.confidence)) -
                Number(isLowConfidence(left.confidence))
            )
            .forEach(field => {
            renderField(field, definitions.get(field.key));
            });
    }

    function updateTypeNote() {
        const definition = typeDefinition(documentTypeSelect.value);
        $("documentTypeNote").textContent = definition
            ? `${definition.description} ${
                definition.provisional ? "Schema PROVISÓRIO." : ""
            }`
            : "Os schemas iniciais são provisórios e precisam ser validados.";
    }

    function documentTypeLabel(documentType) {
        return typeDefinition(documentType)?.label || documentType || "Genérico";
    }

    function clearPreview() {
        if (localPreviewUrl) {
            URL.revokeObjectURL(localPreviewUrl);
            localPreviewUrl = null;
        }
        pdfPreview.removeAttribute("src");
        imagePreview.removeAttribute("src");
        pdfPreview.hidden = true;
        imagePreview.hidden = true;
        placeholder.hidden = false;
        $("downloadFile").hidden = true;
        zoom = 1;
        previewTransform.style.transform = "";
        $("zoomValue").textContent = "100%";
    }

    function updatePreview(doc) {
        clearPreview();
        $("originalFileName").textContent = doc
            ? doc.filename
            : "Nenhum documento selecionado";
        $("fileMetadata").textContent = doc
            ? `${String(doc.content_type || "arquivo").replace("image/", "").replace("application/", "").toUpperCase()} • ${sedaFormatBytes(doc.size)}`
            : "Selecione um documento para visualizar";

        if (!doc) return;

        const url = sedaFileUrl(doc.id);
        const isPdf = doc.content_type === "application/pdf" ||
            /\.pdf$/i.test(doc.filename);
        placeholder.hidden = true;
        if (isPdf) {
            pdfPreview.src = url;
            pdfPreview.hidden = false;
        } else {
            imagePreview.src = url;
            imagePreview.hidden = false;
        }
        const download = $("downloadFile");
        download.href = url;
        download.download = doc.filename;
        download.hidden = false;
    }

    function showDocument(doc) {
        currentDocument = doc;
        const fields = doc && Array.isArray(doc.fields) ? doc.fields : [];
        const hasStructuredData = fields.some(field =>
            field.key !== "texto_bruto" && isPopulated(field.value)
        );
        const rawText = fields.find(field => field.key === "texto_bruto")?.value;
        let feedback = doc && doc.ocr_error ? doc.ocr_error : "";
        if (doc && !feedback && !hasStructuredData) {
            feedback = isPopulated(rawText)
                ? "O texto foi lido, mas não contém dados reconhecíveis para este tipo de documento. Confira os campos ou preencha-os manualmente."
                : "Nenhum dado legível foi reconhecido para este tipo de documento. Confira o arquivo ou preencha os campos manualmente.";
        }
        $("exportDocumentButton").disabled = !doc;
        $("ocrFeedback").hidden = !feedback;
        $("ocrFeedback").textContent = feedback;
        updateStatus(doc ? doc.status : "review");
        updatePreview(doc);
        renderFields(doc);
        documentTypeSelect.value = doc?.document_type || "generico";
        updateTypeNote();
        $("confirmFreeTierPrivacy").checked = false;
        const method = doc?.extraction_method === "llm"
            ? "EXTRAÇÃO IA"
            : "EXTRAÇÃO LOCAL";
        const badge = $("extractionMethodBadge");
        const badgeIcon = badge.querySelector("i");
        badge.replaceChildren(
            ...(badgeIcon ? [badgeIcon] : []),
            document.createTextNode(method)
        );

        const valuesCount = fields.filter(field =>
            field.key !== "texto_bruto" && isPopulated(field.value)
        ).length;
        $("fieldCount").textContent = `${valuesCount} campos preenchidos`;
        setFormEnabled(Boolean(doc));
    }

    function updateCounts() {
        const pending = documents.filter(doc => doc.status === "review").length;
        $("pendingCount").textContent = pending === 1
            ? "1 documento pendente"
            : `${pending} documentos pendentes`;
        $("sidebarPending").textContent = String(pending);
        sedaSetUnreadNotifications(pending);
    }

    async function loadDocument(id) {
        const requestId = ++documentLoadId;
        if (!id) {
            showDocument(null);
            return;
        }
        setFormEnabled(false);
        $("exportDocumentButton").disabled = true;
        try {
            const doc = await sedaRequest(`/documents/${encodeURIComponent(id)}`);
            if (requestId !== documentLoadId || select.value !== id) return;
            showDocument(doc);
            sedaClearPageError();
        } catch (error) {
            if (requestId !== documentLoadId || select.value !== id) return;
            sedaShowPageError(error.message);
            showDocument(null);
        }
    }

    async function loadDocuments(selectedId) {
        try {
            documents = await sedaGetDocuments();
            updateCounts();
            select.replaceChildren();

            if (documents.length === 0) {
                const option = document.createElement("option");
                option.value = "";
                option.textContent = "Nenhum documento disponível";
                select.append(option);
                showDocument(null);
                return;
            }

            documents.forEach(doc => {
                const option = document.createElement("option");
                option.value = doc.id;
                option.textContent = `${doc.filename} — ${sedaStatusLabel(doc.status)} · ${documentTypeLabel(doc.document_type)}`;
                select.append(option);
            });

            const nextId = selectedId && documents.some(doc => doc.id === selectedId)
                ? selectedId
                : documents.find(doc => doc.status === "review")?.id || documents[0].id;
            select.value = nextId;
            await loadDocument(nextId);
            sedaClearPageError();
        } catch (error) {
            select.replaceChildren();
            const option = document.createElement("option");
            option.value = "";
            option.textContent = "Falha ao carregar documentos";
            select.append(option);
            showDocument(null);
            sedaShowPageError(error.message);
        }
    }

    async function loadDocumentTypes() {
        documentTypes = await sedaGetDocumentTypes();
        documentTypeSelect.replaceChildren();
        documentTypes.forEach(type => {
            const option = document.createElement("option");
            option.value = type.key;
            option.textContent = `${type.label}${type.provisional ? " (provisório)" : ""}`;
            documentTypeSelect.append(option);
        });
        updateTypeNote();
    }

    function collectFields(rejectionReason) {
        const originalFields = new Map(
            (currentDocument?.fields || []).map(field => [field.key, field])
        );
        const fields = [...fieldsContainer.querySelectorAll(".dynamic-field")].map(container => {
            const key = container.dataset.fieldKey;
            let value;
            if (container.dataset.fieldType === "table") {
                value = [...container.querySelectorAll("tbody tr")]
                    .map(row => Object.fromEntries(
                        [...row.querySelectorAll("[data-table-column]")].map(input => [
                            input.dataset.tableColumn,
                            input.value.trim()
                        ])
                    ))
                    .filter(row => Object.values(row).some(item => item !== ""));
            } else {
                const input = container.querySelector("[data-field-value]");
                value = input.value.trim();
            }

            const original = originalFields.get(key);
            const field = {
                key,
                label: original?.label || container.querySelector("label").textContent,
                value
            };
            if (original && Object.prototype.hasOwnProperty.call(original, "confidence")) {
                field.confidence = original.confidence;
            }
            if (original && Object.prototype.hasOwnProperty.call(original, "source_snippet")) {
                field.source_snippet = original.source_snippet;
            }
            return field;
        });

        if (rejectionReason) {
            const observations = fields.find(field => field.key === "observacoes");
            if (observations && typeof observations.value === "string") {
                observations.value = [
                    observations.value,
                    `Motivo da rejeição: ${rejectionReason}`
                ].filter(Boolean).join("\n");
            }
        }
        return fields;
    }

    async function saveDocument(status, rejectionReason) {
        if (!currentDocument) return;
        const docBeingSaved = currentDocument;
        const fields = collectFields(rejectionReason);
        const buttons = [$("approveButton"), $("rejectButton"), $("confirmReject")];
        buttons.forEach(button => { button.disabled = true; });
        setFormEnabled(false);
        try {
            await sedaUpdateDocument(
                docBeingSaved.id,
                fields,
                status
            );
            const doc = documents.find(item => item.id === docBeingSaved.id);
            if (doc) {
                doc.status = status;
                doc.fields = fields;
            }
            updateCounts();
            const savedOption = [...select.options].find(option =>
                option.value === docBeingSaved.id
            );
            if (savedOption) {
                savedOption.textContent = `${docBeingSaved.filename} — ${sedaStatusLabel(status)} · ${documentTypeLabel(docBeingSaved.document_type)}`;
            }
            if (currentDocument !== docBeingSaved) return;
            docBeingSaved.fields = fields;
            docBeingSaved.status = status;
            updateStatus(status);
            setFormEnabled(true);
            $("resultIcon").classList.toggle("rejected", status === "rejected");
            $("resultTitle").textContent = status === "approved"
                ? "Documento aprovado!"
                : "Documento rejeitado";
            $("resultMessage").textContent = status === "approved"
                ? "Os dados revisados foram salvos."
                : "A rejeição e o motivo informado foram salvos.";
            resultModal.show();
            sedaClearPageError();
        } catch (error) {
            sedaShowPageError(error.message);
            if (currentDocument === docBeingSaved) setFormEnabled(true);
        } finally {
            setFormEnabled(Boolean(currentDocument));
            $("confirmReject").disabled = false;
        }
    }

    function normalizeFieldValue(value) {
        return Array.isArray(value)
            ? JSON.stringify(value)
            : String(value ?? "").trim();
    }

    $("notificationButton").addEventListener("click", () => {
        const pending = documents.filter(doc => doc.status === "review").length;
        notify(pending
            ? `Há ${pending} documento(s) aguardando leitura e conferência.`
            : "Não há documentos pendentes de leitura.");
    });

    select.addEventListener("change", () => loadDocument(select.value));

    documentTypeSelect.addEventListener("change", () => {
        updateTypeNote();
        setFormEnabled(true);
    });

    fieldsContainer.addEventListener("click", event => {
        const button = event.target.closest("button[data-table-action]");
        if (!button) return;
        const container = button.closest(".dynamic-field");
        const body = container?.querySelector("tbody");
        if (!body) return;

        if (button.dataset.tableAction === "add-row") {
            appendTableRow(body, JSON.parse(button.dataset.columns));
            markFieldEdited(container);
        } else if (button.dataset.tableAction === "remove-row") {
            button.closest("tr").remove();
            markFieldEdited(container);
        }
    });

    fieldsContainer.addEventListener("input", event => {
        if (event.target.matches("[data-review-confirm]")) return;
        markFieldEdited(event.target.closest(".dynamic-field"));
    });

    fieldsContainer.addEventListener("change", event => {
        if (event.target.matches("[data-review-confirm]")) {
            updateApprovalReviewStatus();
        }
    });

    reextractButton.addEventListener("click", async () => {
        if (!currentDocument || reextractButton.disabled) return;
        const docBeingReextracted = currentDocument;
        const selectedType = documentTypeSelect.value;
        const confirmPrivacy = $("confirmFreeTierPrivacy").checked;
        setFormEnabled(false);
        try {
            const updated = await sedaReextractDocument(
                docBeingReextracted.id,
                selectedType,
                confirmPrivacy
            );
            const cached = documents.find(doc => doc.id === updated.id);
            if (cached) Object.assign(cached, updated);
            const option = [...select.options].find(item => item.value === updated.id);
            if (option) {
                option.textContent = `${updated.filename} — ${sedaStatusLabel(updated.status)} · ${documentTypeLabel(updated.document_type)}`;
            }
            if (currentDocument === docBeingReextracted) {
                showDocument(updated);
                sedaClearPageError();
                notify(updated.ocr_error || "Documento reextraído com o tipo selecionado.");
            }
        } catch (error) {
            sedaShowPageError(error.message);
            if (currentDocument === docBeingReextracted) setFormEnabled(true);
        } finally {
            setFormEnabled(Boolean(currentDocument));
        }
    });

    $("exportDocumentButton").addEventListener("click", async () => {
        if (!currentDocument) return;

        const doc = currentDocument;
        const button = $("exportDocumentButton");
        button.disabled = true;
        try {
            const filename = `Dados_${doc.filename.replace(/\.[^.]+$/, "")}.xlsx`;
            let fieldsSaved = false;
            if (doc.status === "review") {
                const fields = collectFields();
                const savedValues = new Map(
                    (doc.fields || []).map(field => [
                        field.key,
                        normalizeFieldValue(field.value)
                    ])
                );
                const hasChanges = fields.some(
                    field => savedValues.get(field.key) !== normalizeFieldValue(field.value)
                );
                if (hasChanges) {
                    await sedaUpdateDocument(doc.id, fields, doc.status);
                    doc.fields = fields;
                    fieldsSaved = true;
                }
            }
            await sedaExportDocument(doc.id, filename);
            sedaClearPageError();
            notify(fieldsSaved
                ? "Alterações salvas e planilha exportada."
                : "Planilha exportada com sucesso.");
        } catch (error) {
            sedaShowPageError(error.message);
        } finally {
            button.disabled = currentDocument !== doc || select.value !== doc.id;
        }
    });

    $("zoomIn").addEventListener("click", () => {
        zoom = Math.min(zoom + 0.1, 2);
        previewTransform.style.transform = `scale(${zoom})`;
        $("zoomValue").textContent = `${Math.round(zoom * 100)}%`;
    });
    $("zoomOut").addEventListener("click", () => {
        zoom = Math.max(zoom - 0.1, 0.5);
        previewTransform.style.transform = `scale(${zoom})`;
        $("zoomValue").textContent = `${Math.round(zoom * 100)}%`;
    });
    $("zoomReset").addEventListener("click", () => {
        zoom = 1;
        previewTransform.style.transform = "";
        $("zoomValue").textContent = "100%";
    });

    $("originalFile").addEventListener("change", event => {
        const input = event.currentTarget;
        const file = input.files && input.files[0];
        if (!file) return;
        const supportedExtension = /\.(pdf|jpe?g|png)$/i.test(file.name);
        const supportedType = [
            "application/pdf",
            "image/jpeg",
            "image/png"
        ].includes(file.type);
        if (!supportedExtension || (file.type && !supportedType)) {
            notify("Formato inválido. Utilize PDF, JPG ou PNG.");
            input.value = "";
            return;
        }
        if (file.size === 0 || file.size > 10 * 1024 * 1024) {
            notify("O arquivo deve ter até 10 MB e não pode estar vazio.");
            input.value = "";
            return;
        }
        if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
        localPreviewUrl = URL.createObjectURL(file);
        placeholder.hidden = true;
        $("originalFileName").textContent = file.name;
        $("fileMetadata").textContent = `${file.type || "Arquivo"} • ${sedaFormatBytes(file.size)}`;
        if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) {
            imagePreview.hidden = true;
            imagePreview.removeAttribute("src");
            pdfPreview.src = localPreviewUrl;
            pdfPreview.hidden = false;
        } else if (file.type.startsWith("image/") || /\.(jpe?g|png)$/i.test(file.name)) {
            pdfPreview.hidden = true;
            pdfPreview.removeAttribute("src");
            imagePreview.src = localPreviewUrl;
            imagePreview.hidden = false;
        }
        $("downloadFile").href = localPreviewUrl;
        $("downloadFile").download = file.name;
        $("downloadFile").hidden = false;
    });

    $("rejectButton").addEventListener("click", () => {
        $("rejectionReason").value = "";
        $("rejectionError").hidden = true;
        $("confirmReject").disabled = false;
        rejectModal.show();
    });

    $("confirmReject").addEventListener("click", () => {
        const reason = $("rejectionReason").value.trim();
        if (!reason) {
            $("rejectionError").hidden = false;
            return;
        }
        $("confirmReject").disabled = true;
        $("rejectModal").addEventListener(
            "hidden.bs.modal",
            () => saveDocument("rejected", reason),
            { once: true }
        );
        rejectModal.hide();
    });

    form.addEventListener("submit", event => {
        event.preventDefault();
        if ($("approveButton").disabled) return;
        if (!form.reportValidity()) return;
        saveDocument("approved");
    });

    loadDocumentTypes()
        .then(() => loadDocuments())
        .catch(error => sedaShowPageError(error.message));
});
