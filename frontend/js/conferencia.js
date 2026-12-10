document.addEventListener("DOMContentLoaded", () => {
    const $ = id => document.getElementById(id);
    const user = window.sedaGetUser?.() || {};
    const canManage = ["admin", "super_admin"].includes(user.role);
<<<<<<< HEAD
    const canReview = canManage || user.role === "user";
    const canReextract = canReview;
    const canReject = canReview;
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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
    const rejectModal = new bootstrap.Modal($("rejectModal"));
    const resultModal = new bootstrap.Modal($("resultModal"));
    const originModal = new bootstrap.Modal($("originModal"));
    const originImage = $("originImage");
    const originHighlights = $("originHighlights");
    const originMessage = $("originMessage");
    let originRequestId = 0;
    let documents = [];
    let documentTypes = [];
    let currentDocument = null;
    let zoom = 1;
    let documentLoadId = 0;
    let previewLoadId = 0;

    function notify(message, type = "info") {
        window.sedaToast?.(message, type);
    }

    function updateStatus(status) {
        const labels = {
            review: "Aguardando revisão",
            approved: "Documento aprovado",
            rejected: "Documento rejeitado",
            erro_extracao: "Erro na extração",
            error: "Erro no processamento"
        };
        const statusElement = $("documentStatus");
        const dot = document.createElement("span");
        dot.className = "status-dot";
        statusElement.replaceChildren(dot, document.createTextNode(labels[status] || labels.review));
        statusElement.classList.remove("approved", "rejected", "error");
        if (status === "approved") statusElement.classList.add("approved");
        if (status === "rejected" || status === "error" || status === "erro_extracao") {
            statusElement.classList.add("rejected");
        }
    }

    function setFormEnabled(enabled) {
        const canEdit = Boolean(
            enabled &&
<<<<<<< HEAD
            canReview &&
=======
            canManage &&
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
            currentDocument &&
            currentDocument.status === "review" &&
            documentTypeSelect.value === currentDocument.document_type
        );
        const canChooseType = Boolean(
            enabled &&
<<<<<<< HEAD
            canReextract &&
            currentDocument &&
            ["review", "erro_extracao"].includes(currentDocument.status) &&
=======
            canManage &&
            currentDocument &&
            currentDocument.status === "review" &&
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
            documentTypes.length > 0
        );
        fieldsContainer.querySelectorAll("input, textarea, button").forEach(control => {
            control.disabled = control.dataset.alwaysEnabled === "true"
                ? false
                : !canEdit || control.dataset.readonly === "true";
        });
<<<<<<< HEAD
        $("rejectButton").disabled = !canEdit || !canReject;
=======
        $("rejectButton").disabled = !canEdit;
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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
<<<<<<< HEAD
        canReview &&
=======
        canManage &&
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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
        actionCell.className = "table-row-actions";
        const locateButton = document.createElement("button");
        locateButton.type = "button";
        locateButton.className = "table-row-action";
        locateButton.dataset.tableAction = "locate-row";
        locateButton.dataset.alwaysEnabled = "true";
        locateButton.title = "Mostrar onde esta linha está no arquivo original";
        locateButton.innerHTML = '<i class="bi bi-crosshair" aria-hidden="true"></i> Origem';
        const removeButton = document.createElement("button");
        removeButton.type = "button";
        removeButton.className = "table-row-action";
        removeButton.dataset.tableAction = "remove-row";
        removeButton.textContent = "Remover";
        actionCell.append(locateButton, removeButton);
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
        const hasOriginText = field.key !== "texto_bruto" && !Array.isArray(field.value) && (
            (typeof field.value === "string" && field.value.trim()) ||
            (typeof field.source_snippet === "string" && field.source_snippet.trim())
        );
        if (hasOriginText) {
            const originButton = document.createElement("button");
            originButton.type = "button";
            originButton.className = "origin-button";
            originButton.dataset.originField = field.key;
            originButton.dataset.alwaysEnabled = "true";
            originButton.title = "Mostrar onde este valor está no arquivo original";
            originButton.innerHTML = '<i class="bi bi-crosshair" aria-hidden="true"></i> Ver origem';
            heading.append(originButton);
        }
        container.append(heading);

        if (definition?.type === "table" || Array.isArray(field.value)) {
            container.dataset.fieldType = "table";
            const firstRowKeys = Object.keys(
                (Array.isArray(field.value) && field.value[0]) || {}
            );
            const fallbackColumns = (firstRowKeys.length
                ? firstRowKeys
                : currentDocument?.requested_columns || []
            ).map(key => ({ key, label: key }));
            const columns = definition?.columns || fallbackColumns;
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

    function clearOrigin() {
        originHighlights.replaceChildren();
        originImage.hidden = true;
        sedaReleaseBlobFromElement(originImage);
        originImage.onload = null;
        originImage.onerror = null;
    }

    function drawHighlights(rects) {
        originHighlights.replaceChildren();
        const margin = 0.004;
        rects.forEach(rect => {
            const box = document.createElement("div");
            box.className = "origin-highlight";
            box.style.left = `${Math.max(0, rect.x - margin) * 100}%`;
            box.style.top = `${Math.max(0, rect.y - margin) * 100}%`;
            box.style.width = `${(rect.w + margin * 2) * 100}%`;
            box.style.height = `${(rect.h + margin * 2) * 100}%`;
            originHighlights.append(box);
        });
        originHighlights.firstElementChild?.scrollIntoView({
            block: "center",
            behavior: "smooth"
        });
    }

    async function showOrigin(title, candidates) {
        const doc = currentDocument;
        if (!doc) return;
        const texts = [...new Set(
            candidates.map(item => String(item ?? "").trim()).filter(Boolean)
        )];
        const requestId = ++originRequestId;
        $("originFieldName").textContent = title;
        originMessage.textContent = "Localizando o trecho no arquivo original…";
        originMessage.className = "origin-message";
        clearOrigin();
        originModal.show();

        let result = null;
        let failure = "";
        try {
            for (const text of texts) {
                result = await sedaLocateText(doc.id, text.slice(0, 600));
                if (requestId !== originRequestId) return;
                if (result.found) break;
            }
        } catch (error) {
            failure = error.message;
        }
        if (requestId !== originRequestId) return;

        const found = Boolean(result?.found);
        const page = found ? result.page : 1;
        if (failure) {
            originMessage.textContent = `Não foi possível localizar o trecho: ${failure}`;
            originMessage.className = "origin-message warning";
        } else if (found) {
            const total = result.page_count > 1
                ? ` (página ${result.page} de ${result.page_count})`
                : "";
            originMessage.textContent = result.method === "ocr"
                ? `Trecho localizado por OCR${total}. A posição é aproximada; confira o texto.`
                : `Trecho localizado${total}.`;
            originMessage.className = "origin-message success";
        } else {
            originMessage.textContent = result?.method === "unavailable"
                ? "A localização automática exige o Tesseract (OCR) neste arquivo. Mostrando a primeira página para conferência manual."
                : "Não encontrei esse trecho automaticamente (o valor pode ter sido calculado, deduzido ou editado). Mostrando a primeira página para conferência manual.";
            originMessage.className = "origin-message warning";
        }

        originImage.onload = () => {
            originImage.hidden = false;
            if (found) drawHighlights(result.rects);
        };
        originImage.onerror = () => {
            originMessage.textContent = "Não foi possível exibir a página do arquivo original.";
            originMessage.className = "origin-message warning";
        };
        try {
            const blob = await sedaFetchBlob(sedaPageImageUrl(doc.id, page));
            if (requestId !== originRequestId) return;
            sedaReleaseBlobFromElement(originImage);
            const objectUrl = URL.createObjectURL(blob);
            originImage.dataset.objectUrl = objectUrl;
            originImage.src = objectUrl;
        } catch (error) {
            if (requestId !== originRequestId) return;
            originMessage.textContent = `Não foi possível exibir a página: ${error.message}`;
            originMessage.className = "origin-message warning";
        }
    }

    function originForField(container) {
        const key = container.dataset.fieldKey;
        const field = (currentDocument?.fields || []).find(item => item.key === key);
        const input = container.querySelector("[data-field-value]");
        const label = container.querySelector("label")?.textContent || key;
        showOrigin(label, [field?.source_snippet, input?.value]);
    }

    function originForRow(button) {
        const row = button.closest("tr");
        const values = [...row.querySelectorAll("[data-table-column]")]
            .map(input => input.value.trim())
            .filter(Boolean);
        const longest = [...values].sort((a, b) => b.length - a.length)[0];
        showOrigin(
            `Linha: ${values.slice(0, 3).join(" · ") || "sem valores"}`,
            [values.join(" "), longest]
        );
    }

    function updateTypeNote() {
        const definition = typeDefinition(documentTypeSelect.value);
        const selectedCurrentType =
            documentTypeSelect.value === currentDocument?.document_type;
        if (
            selectedCurrentType &&
            currentDocument?.row_layout === "multiple"
        ) {
            const rows = currentDocument.fields?.find(
                field => field.key === "table_rows"
            )?.value;
            const count = Array.isArray(rows) ? rows.length : 0;
            $("documentTypeNote").textContent =
                `${count} linha(s) extraída(s). Edite, adicione ou remova linhas antes de aprovar; use "Origem" para ver onde cada linha está no arquivo.`;
            return;
        }
        if (
            selectedCurrentType &&
            currentDocument?.extraction_mode === "custom"
        ) {
            const count = currentDocument.requested_columns?.length || 0;
            $("documentTypeNote").textContent =
                `${count} coluna(s) definida(s) no upload. A edição manual será preservada na exportação.`;
            return;
        }
        if (
            selectedCurrentType &&
            currentDocument?.extraction_mode === "auto"
        ) {
            $("documentTypeNote").textContent =
                "A IA sugeriu as colunas exibidas; revise e corrija os valores antes de exportar.";
            return;
        }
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
        previewLoadId += 1;
        sedaReleaseBlobFromElement(pdfPreview);
        sedaReleaseBlobFromElement(imagePreview);
        pdfPreview.hidden = true;
        imagePreview.hidden = true;
        placeholder.hidden = false;
        $("downloadFile").hidden = true;
        zoom = 1;
        previewTransform.style.transform = "";
        $("zoomValue").textContent = "100%";
    }

    async function updatePreview(doc) {
        clearPreview();
        $("originalFileName").textContent = doc
            ? doc.filename
            : "Nenhum documento selecionado";
        $("fileMetadata").textContent = doc
            ? `${String(doc.content_type || "arquivo").replace("image/", "").replace("application/", "").toUpperCase()} • ${sedaFormatBytes(doc.size)}`
            : "Selecione um documento para visualizar";

        if (!doc) return;

        const url = sedaFileUrl(doc.id);
        const loadId = ++previewLoadId;
        const isPdf = doc.content_type === "application/pdf" ||
            /\.pdf$/i.test(doc.filename);
        placeholder.hidden = true;
        const target = isPdf ? pdfPreview : imagePreview;
        target.hidden = false;
        try {
            const blob = await sedaFetchBlob(url);
            if (loadId !== previewLoadId) return;
            const objectUrl = URL.createObjectURL(blob);
            target.dataset.objectUrl = objectUrl;
            target.src = objectUrl;
        } catch (error) {
            if (loadId === previewLoadId) sedaShowPageError(error.message);
        }
        const download = $("downloadFile");
        download.href = "#";
        download.download = doc.filename;
        download.hidden = false;
    }

    $("downloadFile").addEventListener("click", async event => {
        event.preventDefault();
        if (!currentDocument) return;
        try {
            const blob = await sedaFetchBlob(sedaFileUrl(currentDocument.id));
            sedaDownload(URL.createObjectURL(blob), currentDocument.filename);
        } catch (error) {
            sedaShowPageError(error.message);
        }
    });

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
<<<<<<< HEAD
        $("exportDocumentButton").disabled = !doc || !canReview;
=======
        $("exportDocumentButton").disabled = !doc || !canManage;
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
        $("ocrFeedback").hidden = !feedback;
        $("ocrFeedback").textContent = feedback;
        const fallbackWarning = doc?.extraction_source === "local_fallback"
            ? doc.fallback_reason ||
                "O Gemini estava indisponível; os dados foram extraídos localmente."
            : "";
        $("extractionWarning").hidden = !fallbackWarning;
        $("extractionWarning").textContent = fallbackWarning;
        updateStatus(doc ? doc.status : "review");
        updatePreview(doc);
        renderFields(doc);
        documentTypeSelect.value = doc?.document_type || "generico";
        updateTypeNote();
        $("confirmFreeTierPrivacy").checked = false;
        const method = doc?.extraction_source === "local_fallback"
            ? "MODO LOCAL · FALLBACK"
            : doc?.row_layout === "multiple"
            ? "IA · VÁRIAS LINHAS"
            : doc?.extraction_mode === "custom"
            ? "IA · COLUNAS DEFINIDAS"
            : doc?.extraction_mode === "auto"
                ? "IA · COLUNAS SUGERIDAS"
                : doc?.extraction_method === "llm"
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
<<<<<<< HEAD
        const sidebarPending = $("sidebarPending");
        if (sidebarPending) sidebarPending.textContent = String(pending);
=======
        $("sidebarPending").textContent = String(pending);
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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

    const conferenceGrid = $("document-panel").parentElement;
    document.querySelectorAll("[data-conference-panel]").forEach(tab => {
        tab.addEventListener("click", () => {
            const panel = tab.dataset.conferencePanel;
            conferenceGrid.dataset.mobilePanel = panel;
            document.querySelectorAll("[data-conference-panel]").forEach(item => {
                item.setAttribute("aria-selected", String(item === tab));
            });
        });
    });

    select.addEventListener("change", () => loadDocument(select.value));

    documentTypeSelect.addEventListener("change", () => {
        updateTypeNote();
        setFormEnabled(true);
    });

    fieldsContainer.addEventListener("click", event => {
        const originButton = event.target.closest("button[data-origin-field]");
        if (originButton) {
            originForField(originButton.closest(".dynamic-field"));
            return;
        }
        const button = event.target.closest("button[data-table-action]");
        if (!button) return;
        if (button.dataset.tableAction === "locate-row") {
            originForRow(button);
            return;
        }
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
            button.disabled = currentDocument !== doc ||
                select.value !== doc.id ||
<<<<<<< HEAD
                !canReview;
=======
                !canManage;
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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
        if (
            sedaUserPreferences().confirmationBeforeReject &&
            !window.confirm("Confirma a rejeição deste documento?")
        ) {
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

    const requestedDocumentId = new URLSearchParams(window.location.search).get("id");
    loadDocumentTypes()
        .then(() => loadDocuments(requestedDocumentId || undefined))
        .catch(error => sedaShowPageError(error.message));
});
