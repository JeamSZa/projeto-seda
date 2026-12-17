# API do S.E.D.A.

Versão da aplicação: **1.0.0**

Base local padrão:

```text
http://127.0.0.1:8000
```

O FastAPI serve a interface e a API na mesma origem e porta. A documentação
interativa fica em `/docs` e o OpenAPI em `/openapi.json`.

O **Gemini é o motor principal**. Quando ele falha, está indisponível, não tem
chave configurada ou não pode ser usado por falta de confirmação de
privacidade no tier gratuito, a leitura local/Tesseract assume e o documento é
identificado com `extraction_source=local_fallback`.

## Autenticação e papéis

Exceto `/`, `/health/live`, `/health/ready` e `POST /auth/login`, os endpoints
exigem:

```http
Authorization: Bearer <access_token>
```

Não envie token em query string, inclusive para baixar arquivos ou imagens.

Papéis:

| Papel | Permissões principais |
|---|---|
| `super_admin` | Todos os documentos/modelos, usuários, reset de senha e auditoria |
| `admin` | Todos os documentos e modelos; sem administração de usuários/auditoria |
| `user` | Somente documentos próprios; pode listar e usar modelos |

Para `user`, documento de outra pessoa retorna `404`, sem revelar se ele
existe. Senha temporária permite apenas `GET /auth/me` e
`POST /auth/change-password`; as demais rotas retornam `403` até a troca.

Cinco falhas de login para a mesma combinação de e-mail/IP bloqueiam novas
tentativas por 15 minutos e retornam `429`. O estado do bloqueio é local ao
processo.

## Convenções

- JSON usa `snake_case`.
- Erros seguem o formato do FastAPI: `{"detail": "mensagem"}`. Erros de
  validação podem trazer uma lista em `detail`.
- Toda resposta recebe `X-Request-ID`; se o cliente enviar esse header, o valor
  é preservado.
- Respostas de documentos, arquivos, exportação e autenticação usam
  `Cache-Control: private, no-store`.
- Datas/horas são strings ISO 8601.
- `version` é a versão otimista do documento. Clientes devem enviar o valor
  lido em `expected_version` ao revisar ou reextrair.
- `batch_id` agrupa arquivos de um lote. Não há endpoint separado para criar
  lote: o cliente gera o identificador e repete o mesmo valor em cada upload.

## Saúde e sistema

| Método | Rota | Autenticação | Descrição |
|---|---|---|---|
| `GET` | `/` | Não | Redireciona para a interface |
| `GET` | `/health/live` | Não | Processo está respondendo |
| `GET` | `/health/ready` | Não | Banco e uploads estão prontos |
| `GET` | `/system/status` | Sim | Diagnóstico de extração, Tesseract e limites |

`GET /health/live` retorna:

```json
{"status": "ok", "version": "1.0.0"}
```

`GET /health/ready` retorna `200` quando banco e pasta de uploads estão
utilizáveis; caso contrário, `503`. Os checks também informam se Gemini e
Tesseract estão configurados/disponíveis, mas a ausência deles não torna a
aplicação “not ready”, porque existe fallback e revisão manual:

```json
{
  "status": "ready",
  "version": "1.0.0",
  "checks": {
    "database": true,
    "uploads_writable": true,
    "gemini_configured": true,
    "tesseract_available": true
  }
}
```

`GET /system/status` retorna versão, motor principal/reserva (refletindo o
provedor realmente configurado: com `SEDA_LLM_PROVIDER=classic`, `primary`
é `tesseract_local` e `fallback` é `null`), provedor
configurado, modelo, tier, necessidade de confirmação no tier gratuito,
disponibilidade/idiomas do Tesseract, limites e papel do usuário. Não retorna
chave de API nem segredo JWT.

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/auth/login` | Autentica e retorna JWT |
| `GET` | `/auth/me` | Usuário autenticado |
| `POST` | `/auth/change-password` | Troca a própria senha e renova o token |
| `GET` | `/dashboard/summary` | Contagens, origens, série mensal e recentes |
| `POST` | `/documents` | Envia e extrai um arquivo |
| `GET` | `/documents` | Lista com paginação e filtros |
| `GET` | `/documents/{id}` | Documento com campos |
| `PUT` | `/documents/{id}` | Salva revisão/aprovação/rejeição |
| `DELETE` | `/documents/{id}` | Remove registro e arquivo |
| `POST` | `/documents/{id}/reextract` | Reextrai preservando correções, por padrão |
| `GET` | `/document-types` | Tipos e schemas documentais |
| `GET` | `/files/{id}` | Arquivo original inline |
| `GET` | `/documents/{id}/pages/{page}/image` | Página renderizada em PNG |
| `GET` | `/documents/{id}/locate?text=...` | Localiza trecho no original |
| `GET` | `/documents/{id}/export` | Excel de um documento |
| `GET` | `/export` | Exportação de vários documentos |
| `GET` | `/templates` | Lista modelos de colunas |
| `POST` | `/templates` | Cria/atualiza modelo (`admin`/`super_admin`) |
| `DELETE` | `/templates/{id}` | Remove modelo (`admin`/`super_admin`) |
| `GET` | `/notifications` | Notificações do usuário, paginadas |
| `GET` | `/notifications/unread-count` | Total não lido |
| `POST` | `/notifications/{id}/read` | Marca uma como lida |
| `POST` | `/notifications/read-all` | Marca todas como lidas |
| `GET` | `/users` | Lista usuários (`super_admin`) |
| `POST` | `/users` | Cria usuário (`super_admin`) |
| `PUT` | `/users/{id}` | Atualiza usuário (`super_admin`) |
| `DELETE` | `/users/{id}` | Exclui usuário (`super_admin`) |
| `POST` | `/users/{id}/reset-password` | Gera senha temporária (`super_admin`) |
| `GET` | `/audit-log` | Auditoria paginada (`super_admin`) |

## Autenticação

### `POST /auth/login`

```json
{
  "email": "nome@empresa.com",
  "password": "senha-do-usuario"
}
```

Resposta `200`:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user": {
    "id": 1,
    "name": "Nome",
    "email": "nome@empresa.com",
    "role": "super_admin"
  },
  "must_change_password": false
}
```

Credencial inválida ou usuário inativo retorna `401`. Bloqueio por tentativas
retorna `429`.

### `GET /auth/me`

Retorna `id`, `name`, `email`, `role` e `must_change_password`.

### `POST /auth/change-password`

```json
{
  "current_password": "senha-atual",
  "new_password": "nova-senha-com-10-ou-mais"
}
```

A nova senha precisa ter pelo menos 10 caracteres e no máximo 72 bytes em
UTF-8. Senha atual incorreta retorna `400`. A troca revoga o token anterior e
retorna um novo `access_token`.

## Documentos

### Objeto documento

Upload, consulta, revisão e reextração retornam o documento com campos.
A listagem retorna metadados e contadores; `fields` só entra com
`include_fields=true`.

Campos principais:

```json
{
  "id": "abc123",
  "filename": "extrato.pdf",
  "status": "review",
  "uploaded_at": "2026-12-12T00:30:00-03:00",
  "size": 123456,
  "content_type": "application/pdf",
  "ocr_error": null,
  "extraction_method": "llm",
  "document_type": "extrato_bancario",
  "extraction_mode": "standard",
  "requested_columns": [],
  "row_layout": "single",
  "extraction_source": "gemini",
  "fallback_reason": null,
  "owner_id": 2,
  "owner_name": "Usuário",
  "batch_id": "lote-2026-12-12-001",
  "page_count": 3,
  "version": 1,
  "updated_at": "2026-12-12T00:30:00-03:00",
  "updated_by": 2,
  "reviewed_at": null,
  "reviewed_by": null,
  "field_count": 7,
  "row_count": 12,
  "low_confidence_count": 2,
  "fields": []
}
```

Upload e reextração também incluem `warnings`, uma lista de avisos para exibir
ao usuário.

Estados (`status`):

| Valor | Significado |
|---|---|
| `review` | Aguardando revisão |
| `approved` | Aprovado |
| `rejected` | Rejeitado |
| `erro_extracao` | Falha legada/erro de extração registrado |

Origens (`extraction_source`):

| Valor | Significado |
|---|---|
| `gemini` | Gemini concluiu a extração |
| `local_fallback` | Gemini não foi usado/concluiu; Tesseract/local substituiu |
| `local` | Leitura local escolhida explicitamente ou provedor `classic` |
| `null` | Registro antigo sem origem conhecida |

`extraction_method` é `llm` para Gemini e `classic` para leitura local.

### Campos extraídos

`fields` é uma lista de objetos:

```json
{
  "key": "valor_total",
  "label": "Valor total",
  "value": "1.250,00",
  "confidence": 0.92,
  "source_snippet": "Total 1.250,00",
  "manual": false,
  "reviewed": false
}
```

- `value` pode ser texto ou lista de linhas (`list[dict[str, str]]`) para
  tabelas.
- `confidence` vai de 0 a 1 e não é probabilidade calibrada.
- `source_snippet` é um trecho curto de evidência, quando disponível.
- `manual=true` indica valor alterado por pessoa.
- `reviewed=true` indica campo confirmado.
- Tabelas podem trazer `row_meta`: lista paralela às linhas de `value`, com
  `confidence`, `source_snippet`, `manual` e `reviewed` **por linha**. A
  `confidence` do campo é a da pior linha. Aprovar exige confirmar cada
  linha com confiança abaixo de 0,8 (ou editá-la); `low_confidence_count`
  conta essas linhas pendentes. Documentos antigos sem `row_meta` seguem a
  regra por campo.
- `texto_bruto` guarda o texto reconhecido na leitura local. Ele não é incluído
  nos campos da listagem.

Em colunas personalizadas de uma linha, as chaves são `column_1`, `column_2`
etc. e os rótulos preservam os cabeçalhos pedidos. Em várias linhas, os dados
ficam principalmente em `table_rows`, cujo valor é uma lista de objetos
`{cabeçalho: valor}`.

### `POST /documents`

Envie `multipart/form-data`, um arquivo por requisição. Para lote, repita a
requisição com o mesmo `batch_id`.

| Campo | Tipo | Padrão | Descrição |
|---|---|---|---|
| `file` | arquivo | obrigatório | PDF, JPG, PNG ou WebP, até 10 MB |
| `extraction_mode` | texto | `standard` | `standard`, `custom` ou `auto` |
| `requested_columns` | JSON em texto | `[]` | Obrigatório em `custom`; proibido nos demais |
| `row_layout` | texto | `single` | `single` ou `multiple`; `multiple` exige `custom`/`auto` |
| `confirm_free_tier_privacy` | booleano | `false` | Confirma documento sintético/anonimizado no tier gratuito |
| `pdf_password` | texto | vazio | Senha de PDF protegido; não é armazenada |
| `batch_id` | texto | vazio | 1–80 caracteres: letras, números, `_` e `-` |

Regras:

- `standard`: usa schema documental e classificação Gemini quando disponível.
- `custom`: 1–20 colunas únicas, cada uma com 1–100 caracteres.
- `auto`: Gemini sugere colunas; não envie `requested_columns`.
- PDF tem no máximo 100 páginas. Imagens têm limites de dimensão/pixels.
- O conteúdo real é validado; extensão ou `Content-Type` falsos são recusados.
- PDF protegido sem senha ou com senha errada retorna `422`.
- Arquivo grande demais retorna `413`; formato não aceito, `415`; arquivo
  vazio/inválido, `400`; parâmetros inválidos, `422`.

Exemplo:

```bash
curl -X POST http://127.0.0.1:8000/documents \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@extrato.pdf" \
  -F "extraction_mode=custom" \
  -F 'requested_columns=["Data","Descrição","Valor"]' \
  -F "row_layout=multiple" \
  -F "batch_id=lote-2026-12-12-001" \
  -F "confirm_free_tier_privacy=false"
```

Sucesso retorna `201`, documento em `review`, `version=1` e `warnings`.

#### Comportamento de fallback no upload

Falha do Gemini não transforma automaticamente o upload em erro HTTP. O
documento é salvo para revisão com resultado local degradado:

```json
{
  "status": "review",
  "extraction_method": "classic",
  "extraction_source": "local_fallback",
  "fallback_reason": "A Gemini API está temporariamente indisponível. Resultado obtido pela extração local...",
  "warnings": ["...revise os campos com atenção."]
}
```

Isso vale para chave ausente/inválida, permissão, modelo indisponível, limite,
timeout, indisponibilidade, resposta inválida e falta de confirmação no tier
gratuito.

- Em `custom` de uma linha, as colunas pedidas são preservadas e preenchidas
  apenas quando o OCR/regras encontram correspondência.
- Em `multiple`, uma estrutura de linhas é preservada para edição manual; sem
  colunas pedidas no modo `auto`, usam-se rótulos reconhecíveis da leitura
  local.
- Em `auto` de uma linha, o fallback usa campos padrão reconhecíveis.
- Células sem evidência ficam vazias. O fallback não equivale ao Gemini.

Se `SEDA_LLM_PROVIDER=classic`, a origem é `local`, não `local_fallback`,
porque a operação somente local foi escolhida na configuração.

### `GET /documents`

Retorna um array JSON ordenado do mais recente para o mais antigo.

| Parâmetro | Padrão | Limites/uso |
|---|---:|---|
| `limit` | `100` | 1–500 |
| `offset` | `0` | maior ou igual a 0 |
| `search` | vazio | Busca parcial em nome do arquivo e nome do dono |
| `status` | vazio | Status exato; `error` é alias de `erro_extracao` |
| `document_type` | vazio | Tipo exato |
| `extraction_source` | vazio | `gemini`, `local_fallback` ou `local` |
| `batch_id` | vazio | Lote exato |
| `include_fields` | `false` | Inclui campos, sem `texto_bruto` |

Exemplo:

```text
GET /documents?status=review&extraction_source=local_fallback&limit=50&offset=0
GET /documents?batch_id=lote-2026-12-12-001&include_fields=true
```

A paginação é informada nos headers:

```http
X-Total-Count: 137
X-Limit: 50
X-Offset: 0
```

`user` só enxerga os próprios documentos, mesmo com filtros. `admin` e
`super_admin` enxergam todos.

### `GET /documents/{id}`

Retorna o documento completo, incluindo `fields` e `texto_bruto` quando
existir. Documento inexistente ou de outro usuário comum retorna `404`.

### `PUT /documents/{id}`

Salva campos e estado de revisão:

```json
{
  "status": "approved",
  "expected_version": 3,
  "fields": [
    {
      "key": "valor_total",
      "label": "Valor total",
      "value": "1.250,00",
      "reviewed": true
    }
  ]
}
```

- `status`: `review`, `approved` ou `rejected`. Envie explicitamente; o padrão
  legado é `approved`.
- `expected_version`: versão lida pelo cliente. Se divergir da atual, retorna
  `409`.
- Até 100 campos, chaves únicas.
- Valor escalar até 20.000 caracteres; tabela até 500 linhas e 30 colunas;
  célula até 5.000 caracteres.
- Alterar um valor marca o campo como manual/revisado e remove confiança e
  trecho de origem da IA.
- Aprovar exige ao menos um campo estruturado preenchido.
- Aprovar com campo de confiança menor que `0.8`, não manual e não revisado
  retorna `422`.
- Sucesso incrementa `version`, atualiza `updated_at`/`updated_by` e, em
  aprovação/rejeição, `reviewed_at`/`reviewed_by`.

A resposta é o documento atualizado com `message`.

### `POST /documents/{id}/reextract`

Reextrai o arquivo armazenado e volta o documento para `review`.

```json
{
  "document_type": "extrato_bancario",
  "extraction_mode": "standard",
  "requested_columns": [],
  "row_layout": "single",
  "confirm_free_tier_privacy": false,
  "use_local_fallback": false,
  "expected_version": 3,
  "preserve_manual_corrections": true
}
```

- `document_type` é obrigatório e deve existir em `GET /document-types`. Em
  `custom`/`auto`, normalmente use `generico`.
- As regras de colunas e `row_layout` são as mesmas do upload.
- `expected_version` divergente retorna `409`, inclusive se o documento mudar
  durante a reextração.
- `preserve_manual_corrections=true` é o padrão: campos manuais/revisados são
  reaplicados sobre a nova extração e o aviso informa quantos foram
  preservados.
- `use_local_fallback=true` força leitura local e retorna
  `extraction_source=local`.
- Sem forçar local, Gemini é tentado primeiro; qualquer falha ou falta de
  confirmação no tier gratuito retorna resultado `local_fallback` com aviso.
- Arquivo original ausente retorna `404`; tipo/modo/colunas inválidos, `422`.

### `DELETE /documents/{id}`

Remove registro e arquivo. `user` só remove os próprios; `admin` e
`super_admin` podem remover qualquer documento. Retorna `message` e `id`.

### Arquivo e preview

`GET /files/{id}` retorna o arquivo original com disposição inline.

`GET /documents/{id}/pages/{page}/image?dpi=110`

- `page` começa em 1.
- `dpi`: 60–200, padrão 110.
- Retorna PNG. Página inexistente retorna `404`.

`GET /documents/{id}/locate?text=1.250,00`

- `text`: 1–600 caracteres.
- Retorna `found`, `page`, `page_count`, `rects` e `method`.
- Cada retângulo tem `x`, `y`, `w`, `h` relativos de 0 a 1.
- `method`: `text-layer`, `ocr`, `unavailable` ou `null`.

### `GET /document-types`

Retorna lista autenticada com `key`, `label`, `description`, `provisional` e
`fields`. Tipos atuais:

- `generico`
- `extrato_bancario`
- `informe_rendimentos`
- `nota_corretagem`

Os schemas específicos são provisórios e devem ser validados com a operação.

## Exportação

### `GET /documents/{id}/export`

Retorna Excel (`.xlsx`) de um documento autorizado. Campos escalares e tabelas
são separados em abas quando aplicável. Sem campo estruturado nem texto
reconhecido, retorna `422`.

### `GET /export`

| Parâmetro | Padrão | Descrição |
|---|---|---|
| `status` | `approved` | `approved`, `review`, `rejected`, `error` ou `erro_extracao` |
| `ids` | vazio | IDs separados por vírgula; máximo de 500 |
| `format` | `xlsx` | `xlsx`, `csv`, `json` ou `docx` |
| `normalize` | `false` | Padroniza datas/valores reconhecidos em extrações por colunas |

Exemplos:

```text
GET /export?status=approved
GET /export?status=approved&ids=<id1>,<id2>&format=xlsx
GET /export?status=approved&ids=<id1>,<id2>&format=csv&normalize=true
```

Para exportar um lote, primeiro liste `GET /documents?batch_id=...`, selecione
os IDs aprovados e envie-os em `ids`.

Regras:

- Sem `ids`, exporta até 500 documentos visíveis no status pedido. Se houver
  mais, retorna `413` e pede seleção.
- Com `ids`, todos precisam existir, estar visíveis ao usuário e ter o status
  pedido. Ausente/invisível retorna `404`; status divergente, `409`.
- Nenhum documento no status retorna `404`.
- CSV, JSON e Word exigem que todos sejam `custom` ou `auto`; caso contrário,
  `422`.
- Documentos padrão e documentos `multiple` não dinâmicos não devem ser
  misturados na mesma exportação; a API retorna `422`.
- Excel e CSV protegem valores que poderiam ser interpretados como fórmula.
- A resposta é download em memória; nenhum arquivo de exportação fica em
  `uploads`.

## Modelos de colunas

### `GET /templates`

Qualquer usuário autenticado pode listar. Cada item tem `id`, `name`,
`columns`, `row_layout`, `created_at`, `updated_at`, `owner_id` e
`owner_name`.

### `POST /templates`

Somente `admin` e `super_admin`.

```json
{
  "name": "Notas de corretagem",
  "columns": ["Operação", "Código", "Quantidade", "Preço", "Valor"],
  "row_layout": "multiple"
}
```

- Nome: 1–60 caracteres.
- Colunas: 1–20, únicas, 1–100 caracteres cada.
- Se já existir modelo com o mesmo nome, sem diferenciar maiúsculas, ele é
  atualizado.
- Limite de 50 modelos; ao atingir, retorna `409`.

### `DELETE /templates/{id}`

Somente `admin` e `super_admin`. Inexistente retorna `404`.

## Dashboard e notificações

### `GET /dashboard/summary`

Retorna:

- `counts`: `total`, `review`, `approved`, `rejected`, `error`;
- `sources`: contagem por `extraction_source`;
- `monthly`: últimos seis meses;
- `recent_documents`: até oito documentos recentes.

Para `user`, tudo é limitado aos próprios documentos.

### Notificações

`GET /notifications` aceita:

| Parâmetro | Padrão | Limites |
|---|---:|---|
| `unread_only` | `false` | booleano |
| `limit` | `10` | 1–100 |
| `offset` | `0` | maior ou igual a 0 |

Resposta:

```json
{
  "items": [],
  "total": 0,
  "limit": 10,
  "offset": 0
}
```

Cada item tem `id`, `type`, `title`, `message`, `document_id`, `created_at` e
`read_at`. Somente notificações do próprio usuário são retornadas.

- `GET /notifications/unread-count` retorna `{"count": 0}`.
- `POST /notifications/{id}/read` retorna a notificação e `read_at`; item de
  outra pessoa retorna `404`.
- `POST /notifications/read-all` retorna `{"updated_count": 0}`.

Notificações não incluem valores extraídos nem conteúdo do documento.

## Usuários e auditoria

Todas as rotas desta seção exigem `super_admin`.

### `GET /users`

Lista usuários com `id`, `name`, `email`, `role`, `is_active`,
`must_change_password`, `created_at` e `last_login_at`.

### `POST /users`

```json
{
  "name": "Nome do usuário",
  "email": "nome@empresa.com",
  "password": "senha-temporaria",
  "role": "user"
}
```

`role` deve ser `super_admin`, `admin` ou `user`. E-mail é normalizado para
minúsculas e precisa ser único. Sucesso retorna `201`; e-mail duplicado,
`409`; dados inválidos, `422`. O usuário nasce ativo e com troca de senha
obrigatória.

### `PUT /users/{id}`

Atualiza qualquer subconjunto de `name`, `email`, `role` e `is_active`.

- E-mail inválido retorna `422`; duplicado, `409`.
- Super Admin não pode rebaixar ou desativar a própria conta.
- O sistema precisa manter pelo menos um Super Admin ativo.
- Mudança de papel ou ativação revoga tokens anteriores do usuário.

### `DELETE /users/{id}`

Exclui o usuário, transfere documentos e modelos para o Super Admin que fez a
ação e remove notificações do usuário excluído. Não permite excluir a própria
conta nem o último Super Admin ativo; nesses casos retorna `409`.

### `POST /users/{id}/reset-password`

Gera senha temporária, exige troca no próximo acesso e revoga tokens
anteriores:

```json
{
  "temporary_password": "<gerada>",
  "must_change_password": true
}
```

Entregue a senha temporária por canal seguro e não a registre em log.

### `GET /audit-log`

Parâmetros `limit` (1–500, padrão 100) e `offset` (padrão 0). Retorna array
com `id`, `user_id`, `user_name`, `action`, `document_id`, `ip` e
`created_at`. A auditoria não grava senhas, tokens, chave Gemini nem conteúdo
dos documentos.

## Códigos de resposta

| Código | Uso principal |
|---:|---|
| `200` | Consulta, atualização, login, exportação ou ação concluída |
| `201` | Documento enviado ou usuário criado |
| `400` | Arquivo vazio/inválido ou senha atual incorreta |
| `401` | Token ausente, inválido, expirado/revogado ou credencial inválida |
| `403` | Papel sem permissão ou troca de senha pendente |
| `404` | Recurso inexistente ou invisível para o usuário |
| `409` | Conflito de versão, status, e-mail, modelo ou regra administrativa |
| `413` | Arquivo, página, imagem ou seleção de exportação grande demais |
| `415` | Formato ou tipo de arquivo não aceito/divergente |
| `422` | Parâmetro, coluna, campo, senha de PDF ou regra de revisão inválida |
| `429` | Bloqueio temporário de login |
| `500` | Falha interna de armazenamento, leitura ou geração de arquivo |
| `503` | `/health/ready` quando banco/uploads não estão prontos |

Falha do Gemini, isoladamente, não aparece como `502`/`503` no upload ou na
reextração: ela é convertida em fallback local identificado e aviso. Erros de
arquivo, permissão, validação e armazenamento continuam sendo retornados como
erro HTTP.

## Configuração relacionada à API

- `SEDA_LLM_PROVIDER=gemini` é o padrão. `classic` força operação local.
- `GEMINI_API_KEY` ausente não impede o sistema de subir; extrações caem para
  `local_fallback`.
- `SEDA_LLM_DATA_TIER=free` exige `confirm_free_tier_privacy=true` para chamar
  o Gemini. Sem confirmação, usa fallback local.
- `SEDA_JWT_SECRET` é obrigatório e precisa ter pelo menos 32 caracteres.
- `SEDA_DATABASE_PATH` e `SEDA_UPLOAD_DIR` alteram banco e uploads.
- `SEDA_CORS_ORIGINS` aceita origens extras separadas por vírgula, sem
  wildcard. A interface same-origin não depende de CORS.
- `TESSERACT_CMD` aponta o executável quando ele não está no `PATH`.

Consulte o [README](../README.md) para instalação, operação, backup e
privacidade.
