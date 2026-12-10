# API do S.E.D.A.

Base local: `http://localhost:8000`

O backend persiste os documentos em `backend/app.db` e os arquivos em
`backend/uploads/`, independentemente da pasta de onde o servidor é iniciado.
Os caminhos podem ser sobrescritos com `SEDA_DATABASE_PATH` e `SEDA_UPLOAD_DIR`.

## Executar localmente

Execute os comandos abaixo a partir da raiz do projeto. Configure o ambiente
uma vez:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Terminal 1:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Em outro terminal, na raiz do projeto, sirva a pasta `frontend`:

```powershell
python -m http.server 5500 --directory frontend
```

Abra
`http://localhost:5500/documentos.html`. O frontend usa `http://localhost:8000`
por padrão; defina `window.SEDA_API_BASE_URL` antes de carregar `js/api.js` para
usar outra URL.

Antes de iniciar o backend, defina `SEDA_JWT_SECRET` com pelo menos 32
caracteres aleatórios e configure `SEDA_JWT_EXPIRE_MINUTES` (padrão: 60). O
arquivo `.env.example` não contém segredo. Crie o primeiro usuário com:

```powershell
python -m backend.create_superadmin
```

O comando solicita nome, e-mail e senha usando `getpass`; não existe senha
padrão nem usuário inicial automático. Os usuários seguintes são geridos por
Super Admin em `/users`.

Faça login em `POST /auth/login` e envie o token retornado no header
`Authorization` usando o esquema Bearer. `GET /auth/me` consulta a sessão e
`POST /auth/change-password` exige a senha atual e uma senha de pelo menos
10 caracteres. Senhas temporárias precisam ser alteradas antes de usar outras
rotas. Os perfis são `user`, `admin` e `super_admin`; o backend aplica as
permissões e o isolamento por proprietário.

Uploads e imagens são obtidos pelo frontend com `fetch` autenticado e exibidos
com `URL.createObjectURL`; URLs de arquivos não recebem JWT em query string.
O token é armazenado em `sessionStorage`, que reduz persistência em comparação
com `localStorage`, mas continua vulnerável a XSS. A proteção contra força
bruta bloqueia combinações de e-mail e IP após cinco falhas por 15 minutos; o
estado é em memória e não é compartilhado entre processos/servidores.
`GET /audit-log` fica restrito a Super Admin e não registra senhas, tokens ou
conteúdo dos documentos.

O CORS local permite `localhost:5500` e `127.0.0.1:5500`. Para outra origem,
configure `SEDA_CORS_ORIGINS` com uma lista separada por vírgulas. A API procura
o Tesseract no `PATH` e em locais comuns de instalação do Windows. O header
`Authorization` é permitido sem wildcard; origens wildcard são rejeitadas. Se o Tesseract estiver
instalado em outro local, configure `TESSERACT_CMD` antes de iniciar a API
(por exemplo, `$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'`).
O idioma `por` também precisa estar instalado; o log de inicialização informa o
executável encontrado e os idiomas disponíveis.
PDFs com texto selecionável continuam sendo lidos sem Tesseract. Se o OCR não estiver disponível, o upload fica
salvo como pendente e os campos podem ser preenchidos na tela de conferência;
a API informa `ocr_error` em vez de inserir dados fictícios.

Para instalar a dependência de testes e executar a suíte:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
```

O script `backend.evaluate_extraction` avalia a extração clássica local em um
JSONL de amostras sintéticas ou anonimizadas. A aplicação não valida
anonimização; a opção `--confirm-anonymized` é obrigatória. O script não chama
provedores de IA e imprime somente métricas agregadas. Consulte o README para o
formato e o comando de execução.

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Verifica se a API está disponível. |
| `POST` | `/documents` | Envia e processa PDF, JPG, PNG ou WebP, com extração padrão, colunas personalizadas ou colunas sugeridas. |
| `GET` | `/documents` | Lista os documentos e seus metadados. |
| `GET` | `/documents/{id}` | Retorna metadados e campos extraídos/editados. |
| `GET` | `/document-types` | Lista tipos documentais e seus schemas provisórios. |
<<<<<<< HEAD
| `POST` | `/documents/{id}/reextract` | Reprocessa documento pendente ou com erro usando Gemini, ou local explicitamente. Usuários podem reextrair somente documentos próprios; admins e Super Admins podem reextrair qualquer documento. |
| `GET` | `/export` | Exporta documentos aprovados como Excel; usuários exportam somente os próprios documentos. Colunas próprias/sugeridas também aceitam CSV, JSON e Word (`docx`) e `normalize=true`. |
=======
| `POST` | `/documents/{id}/reextract` | Reprocessa documento pendente ou com erro usando Gemini, ou local explicitamente. |
| `GET` | `/export` | Exporta documentos aprovados como Excel; colunas próprias/sugeridas também aceitam CSV, JSON e Word (`docx`) e `normalize=true`. |
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
| `GET` | `/templates` | Lista os modelos de colunas salvos. |
| `POST` | `/templates` | Cria (ou atualiza, se o nome já existir) um modelo: `{name, columns, row_layout}`. |
| `DELETE` | `/templates/{id}` | Remove um modelo. |
| `GET` | `/documents/{id}/locate?text=` | Localiza o texto no arquivo original: `{found, page, page_count, rects[{x,y,w,h}], method}` (coordenadas relativas de 0 a 1). |
| `GET` | `/documents/{id}/pages/{n}/image` | Página `n` do original renderizada em PNG (`dpi` de 60 a 200). |
<<<<<<< HEAD
| `PUT` | `/documents/{id}` | Salva os campos e o estado de revisão. Usuários podem editar, aprovar e rejeitar somente documentos próprios. |
| `DELETE` | `/documents/{id}` | Remove o registro e o arquivo enviado. Usuários podem excluir somente documentos próprios; admins e Super Admins podem excluir qualquer documento. |
| `GET` | `/files/{id}` | Exibe o arquivo original. |
| `GET` | `/documents/{id}/export` | Baixa os campos do documento em Excel; usuários podem exportar somente documentos próprios. |
=======
| `PUT` | `/documents/{id}` | Salva os campos e o estado de revisão. |
| `DELETE` | `/documents/{id}` | Remove o registro e o arquivo enviado. |
| `GET` | `/files/{id}` | Exibe o arquivo original. |
| `GET` | `/documents/{id}/export` | Baixa os campos do documento em Excel. |
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
| `GET` | `/dashboard/summary` | Retorna métricas, série mensal e documentos recentes. |
| `POST` | `/auth/login` | Autentica e retorna token JWT e dados do usuário. |
| `GET` | `/auth/me` | Retorna o usuário autenticado. |
| `POST` | `/auth/change-password` | Altera a senha do usuário autenticado. |
| `GET` | `/notifications` | Lista as notificações do usuário autenticado, com filtro e paginação. |
| `GET` | `/notifications/unread-count` | Retorna a quantidade de notificações não lidas do usuário autenticado. |
| `POST` | `/notifications/{id}/read` | Marca uma notificação própria como lida. |
| `POST` | `/notifications/read-all` | Marca todas as notificações próprias como lidas. |
| `GET/POST` | `/users` | Lista/cria usuários (Super Admin). |
| `PUT` | `/users/{id}` | Altera nome, e-mail, perfil ou estado do usuário (Super Admin). |
<<<<<<< HEAD
| `DELETE` | `/users/{id}` | Exclui usuário (Super Admin); transfere documentos e modelos para quem executou a ação e remove as notificações do usuário. Não permite excluir a própria conta. |
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
| `POST` | `/users/{id}/reset-password` | Emite senha temporária (Super Admin). |
| `GET` | `/audit-log` | Consulta auditoria (Super Admin). |

`PUT /users/{id}` aceita `email` para alterar o e-mail de acesso. O valor é
normalizado para minúsculas, precisa ser válido e único; tentativas de usar
e-mail inválido retornam `422`, e endereço já cadastrado retorna `409`. A
alteração é registrada no log de auditoria sem armazenar o endereço anterior
ou o novo.

### Notificações

Todas as rotas de notificações exigem o header `Authorization` com um token
Bearer válido e retornam
somente registros vinculados ao usuário autenticado, independentemente do
perfil. Uma notificação de outro usuário retorna `404` ao ser marcada como
lida.

`GET /notifications` aceita `unread_only` (booleano, padrão `false`), `limit`
(1–100, padrão `10`) e `offset` (padrão `0`). A resposta contém `items`,
`total`, `limit` e `offset`. Cada item tem `id`, `type`, `title`, `message`,
`document_id` (nullable), `created_at` e `read_at` (nullable).
`GET /notifications/unread-count` retorna `{"count": 0}` quando não há itens
pendentes. As rotas de leitura retornam o item atualizado ou a quantidade
alterada.

O sistema notifica o dono sobre extração concluída, fallback local, falha de
extração, aprovação e rejeição. Admins e Super Admins recebem avisos de novos
documentos aguardando revisão e de campos com confiança abaixo de `0.8`. As
mensagens incluem somente o nome do arquivo e o status, nunca valores extraídos
ou o conteúdo do documento. Notificações lidas há mais de 90 dias são removidas
durante a inicialização do banco.

### Upload

Envie `multipart/form-data` com o campo `file`. O tamanho máximo é 10 MB.
O campo opcional `confirm_free_tier_privacy` é booleano e, por padrão, `false`.
Com Gemini e chave configurados no tier gratuito, somente uma confirmação
afirmativa permite enviar o arquivo ao Gemini; no modo padrão, sem ela, é usada
a extração clássica local.
O campo `extraction_mode` pode ser `standard` (padrão), `custom` ou `auto`.
Para `custom`, envie `requested_columns` como um array JSON de 1 a 20 rótulos
únicos, cada um com até 100 caracteres. Para `auto`, deixe `requested_columns`
vazio; a IA escolhe os cabeçalhos. Cada arquivo produz uma linha de valores.
Os modos `custom` e `auto` dependem do Gemini e nunca substituem
silenciosamente o resultado pedido por uma extração local. Se a extração falhar,
o upload é mantido com status `erro_extracao`; falhas transitórias retornam
`503` e `Retry-After`, e erros de configuração retornam um status `4xx`
acionável. Com Gemini configurado no tier gratuito, a API retorna `428` antes de
enviar ou persistir o arquivo. O modo `standard` funciona sem Gemini; após
esgotar os retries em falha transitória, faz fallback local. Erros de
configuração e respostas inválidas não fazem fallback.

Exemplo de campos do formulário para colunas próprias:

```text
extraction_mode=custom
requested_columns=["Cliente","CPF/CNPJ","Valor total"]
```

Para a IA sugerir as colunas, envie `extraction_mode=auto` e
`requested_columns=[]`.
Uma extração concluída retorna `201` e um documento com `id`, `filename`,
`status`, `uploaded_at`, `size` (bytes), `content_type`, `fields` e, se
necessário, `ocr_error`. Também retorna `extraction_method` (`classic` ou
`llm`), `document_type`, `extraction_mode`, `requested_columns`,
`extraction_source` (`gemini`, `local` ou `local_fallback`),
`fallback_reason` e `warnings` (lista de avisos; vazia sem avisos). Se uma
extração por colunas falhar, a resposta de erro inclui o `document_id` e o
status `erro_extracao` em `detail`, para permitir nova tentativa. Conteúdo do
documento, chave de API e erros brutos do provedor não são registrados nos logs.

Falhas mapeadas:

| HTTP | Significado |
|---|---|
| `400` | Configuração/requisição Gemini inválida; verifique provedor, chave e modelo. |
<<<<<<< HEAD
| `403` | Permissões ou restrições do projeto/chave. |
| `404` | Modelo configurado indisponível/inexistente. |
| `502` | Chave Gemini rejeitada ou resposta estruturada inválida do provedor. |
=======
| `401` | Chave Gemini rejeitada. |
| `403` | Permissões ou restrições do projeto/chave. |
| `404` | Modelo configurado indisponível/inexistente. |
| `502` | Resposta estruturada inválida do provedor. |
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
| `503` | Falha transitória após retries ou circuit breaker aberto; inclui `Retry-After`. |
| `428` | Confirmação de privacidade exigida no tier gratuito. |

Campos adicionais do upload:

- `row_layout`: `single` (padrão, uma linha por arquivo) ou `multiple` (uma linha
  por registro do documento; exige `extraction_mode` `custom` ou `auto`). No modo
  `multiple` os dados ficam em um único campo `table_rows` cujo valor é uma lista
  de objetos `{cabeçalho: valor}`; a confiança do campo é a média das linhas.
- `pdf_password`: senha para abrir PDFs protegidos. Sem ela a API retorna `422`.
  Uma cópia sem senha é guardada; a senha não é armazenada.
- Formatos aceitos: PDF, JPG, PNG e WebP.
- Um cabeçalho pode conter uma conta ou pedido de dedução entre parênteses, por
  exemplo `Total (Quantidade × Preço unitário)`.

### Tipos documentais e reextração

`GET /document-types` retorna as chaves, rótulos, descrições e campos de cada
tipo. Os schemas `generico`, `extrato_bancario`, `informe_rendimentos` e
`nota_corretagem` são **provisórios** e devem ser validados com a empresa. A
classificação automática é feita apenas com Gemini habilitado e autorizado;
sem isso, o upload usa o tipo `generico` e a extração local.

Para mudar o tipo de um documento pendente ou tentar novamente um documento com
status `erro_extracao`, envie JSON para
`POST /documents/{id}/reextract`:

```json
{
  "document_type": "extrato_bancario",
  "confirm_free_tier_privacy": false
}
```

O arquivo original precisa estar disponível na pasta de uploads. Em tier gratuito, defina
`confirm_free_tier_privacy` como `true` somente para arquivos sintéticos ou
devidamente anonimizados; caso contrário, o modo padrão permanece local e os
modos `custom`/`auto` não enviam nem persistem esse arquivo. A
aplicação não detecta nem valida anonimização. Para solicitar explicitamente
extração local no modo padrão, envie `use_local_fallback: true`:

```json
{
  "document_type": "generico",
  "use_local_fallback": true
}
```

Essa opção não pode ser combinada com `custom` ou `auto`. A resposta contém o
documento atualizado, incluindo o tipo, os campos reextraídos,
`extraction_source`, `fallback_reason` e `warnings`. Uma extração concluída
retorna o documento ao status `review`. Na tela Documentos, o botão **Extrair
localmente** disponibiliza essa alternativa para arquivos com falha, sem enviar
o conteúdo ao Gemini; os campos do modo padrão devem ser conferidos na etapa 2.

### Campos extraídos

`fields` é uma lista de objetos `{ "key", "label", "value" }`, com os campos
opcionais `confidence` (0 a 1) e `source_snippet` quando fornecidos pelo Gemini.
Nos modos de colunas, as chaves são `column_1`, `column_2` etc.; os rótulos
preservam os cabeçalhos escolhidos ou sugeridos e os valores são editáveis na
tela de conferência.
Clientes antigos continuam compatíveis sem esses metadados. O tipo `generico`
mantém as chaves `cliente`, `documento`, `periodo`, `valor_total`,
`instituicao` e `observacoes`; os demais tipos usam os campos descritos em
`GET /document-types`. Valores de tabela são listas de objetos string, por
exemplo:

```json
{
  "key": "lancamentos",
  "label": "Lançamentos",
  "value": [
    { "data": "01/01/2026", "descricao": "Exemplo", "valor": "10,00", "saldo": "10,00" }
  ]
}
```

`texto_bruto` contém o texto reconhecido pela extração clássica para consulta e
não é substituído ao salvar a revisão. No fluxo Gemini, esse campo fica vazio
para evitar persistir uma cópia desnecessária do conteúdo integral do documento.
Para incluir os campos resumidos na listagem sem o texto OCR completo, use
`GET /documents?include_fields=true`.

A tela de conferência exibe confiança e trecho de origem quando disponíveis.
Campos com confiança abaixo de `0.8` aparecem primeiro e precisam ser editados
ou confirmados explicitamente antes da aprovação pela interface. Essa validação
é feita no frontend; clientes que chamem a API diretamente devem implementar a
política de revisão adequada ao seu fluxo.

O OCR preenche apenas valores encontrados no arquivo. Campos não identificados
ficam vazios para conferência manual; não são usados valores fictícios.
Na exportação, os campos estruturados são usados quando há valores. Se nenhum
for identificado, a planilha contém o texto reconhecido pelo OCR; sem campos
preenchidos nem texto reconhecido, a API retorna `422`.

### Exportação em lote

`GET /export` gera um arquivo em memória. Por padrão, exporta somente documentos
<<<<<<< HEAD
aprovados como `.xlsx`. Usuários comuns veem e exportam somente documentos de sua
propriedade. Para exportar IDs específicos, informe-os separados por vírgula; eles
precisam existir, pertencer ao usuário (quando aplicável) e corresponder ao status
solicitado. O parâmetro `status` pode ser `approved`, `review`, `rejected` ou
`error`. O parâmetro `format` aceita `xlsx`, `csv` ou `json`.
=======
aprovados como `.xlsx`. Para exportar IDs específicos, informe-os separados por
vírgula; eles precisam existir e corresponder ao status solicitado. O parâmetro
`status` pode ser `approved`, `review`, `rejected` ou `error`. O parâmetro
`format` aceita `xlsx`, `csv` ou `json`.
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0

```text
GET /export?status=approved&ids=<id1>,<id2>
GET /export?status=approved&ids=<id1>,<id2>&format=csv
```

Em extrações personalizadas/automáticas, a exportação em lote gera uma tabela
única: uma linha por arquivo, cabeçalhos definidos/sugeridos e a coluna `Arquivo`
para rastrear a origem. Perfis diferentes são alinhados em uma união de colunas;
valores não presentes em um documento ficam vazios. Excel e CSV protegem valores
que poderiam ser interpretados como fórmulas. CSV e JSON estão disponíveis
somente para essas extrações por colunas. Para tipos padrão, use Excel: cada tipo
recebe uma aba própria e campos de tabela ganham abas tabulares relacionadas por
`documento_id`. A exportação individual por
`GET /documents/{id}/export` continua em Excel e também separa tabelas em abas
próprias. Os arquivos são transmitidos sem serem salvos em `uploads/`.

### Estados

| API | Tela |
|---|---|
| `review` | Pendente |
| `approved` | Processado / Aprovado |
| `rejected` | Rejeitado |
| `error` | Erro |
| `erro_extracao` | Falha na extração; arquivo preservado para nova tentativa |

Para aprovar, envie `PUT /documents/{id}` com `fields` e `status: "approved"`.
Para rejeitar, envie os mesmos campos com `status: "rejected"`. O status pode
ser omitido para manter compatibilidade com clientes antigos; nesse caso, o
documento é aprovado.

Exemplo:

```json
{
  "status": "approved",
  "fields": [
    { "key": "cliente", "label": "Nome do cliente", "value": "Cliente" },
    { "key": "documento", "label": "CPF / CNPJ", "value": "000.000.000-00" },
    { "key": "periodo", "label": "Período de referência", "value": "01/11/2026" },
    { "key": "valor_total", "label": "Valor Total", "value": "1250.00" },
    { "key": "instituicao", "label": "Instituição financeira", "value": "Banco" },
    { "key": "observacoes", "label": "Observações", "value": "" }
  ]
}
```

## Limites atuais do projeto

- O OCR é uma extração inicial baseada em texto e padrões comuns; os campos
  precisam ser conferidos por uma pessoa.
- Gemini é opcional para o modo padrão, mas necessário para extração por
  colunas. O acesso ao modelo e ao tier gratuito depende da configuração e da
  conta Google. Não há detecção automática de dados pessoais ou anonimização.
- O retry e circuit breaker do Gemini são locais ao processo; o limite de
  tentativas não é distribuído entre múltiplas instâncias.
