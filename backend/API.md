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

O CORS local permite `localhost:5500` e `127.0.0.1:5500`. Para outra origem,
configure `SEDA_CORS_ORIGINS` com uma lista separada por vírgulas. A API procura
o Tesseract no `PATH` e em locais comuns de instalação do Windows. Se estiver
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
| `POST` | `/documents` | Envia e processa um PDF, JPG ou PNG. |
| `GET` | `/documents` | Lista os documentos e seus metadados. |
| `GET` | `/documents/{id}` | Retorna metadados e campos extraídos/editados. |
| `GET` | `/document-types` | Lista tipos documentais e seus schemas provisórios. |
| `POST` | `/documents/{id}/reextract` | Reprocessa um documento pendente usando um tipo escolhido. |
| `GET` | `/export` | Exporta documentos aprovados em uma planilha Excel com várias abas. |
| `PUT` | `/documents/{id}` | Salva os campos e o estado de revisão. |
| `DELETE` | `/documents/{id}` | Remove o registro e o arquivo enviado. |
| `GET` | `/files/{id}` | Exibe o arquivo original. |
| `GET` | `/documents/{id}/export` | Baixa os campos do documento em Excel. |
| `GET` | `/dashboard/summary` | Retorna métricas, série mensal e documentos recentes. |

### Upload

Envie `multipart/form-data` com o campo `file`. O tamanho máximo é 10 MB.
O campo opcional `confirm_free_tier_privacy` é booleano e, por padrão, `false`.
Quando o tier estiver configurado como gratuito, somente uma confirmação
afirmativa permite enviar o arquivo ao Gemini; sem ela, é usada a extração
clássica local.
O endpoint retorna `201` e um documento com `id`, `filename`, `status`,
`uploaded_at`, `size` (bytes), `content_type`, `fields` e, se necessário,
`ocr_error`. Também retorna `extraction_method`, com `classic` ou `llm`.
Também retorna `document_type`, que identifica o schema utilizado.
Avisos de configuração e fallback são sanitizados em `ocr_error`; conteúdo do
documento e erros brutos do provedor não são registrados nos logs.

### Tipos documentais e reextração

`GET /document-types` retorna as chaves, rótulos, descrições e campos de cada
tipo. Os schemas `generico`, `extrato_bancario`, `informe_rendimentos` e
`nota_corretagem` são **provisórios** e devem ser validados com a empresa. A
classificação automática é feita apenas com Gemini habilitado e autorizado;
sem isso, o upload usa o tipo `generico` e a extração local.

Para mudar o tipo de um documento pendente, envie JSON para
`POST /documents/{id}/reextract`:

```json
{
  "document_type": "extrato_bancario",
  "confirm_free_tier_privacy": false
}
```

O documento precisa estar em estado `review`, e seu arquivo original precisa
estar disponível na pasta de uploads. Em tier gratuito, defina
`confirm_free_tier_privacy` como `true` somente para arquivos sintéticos ou
devidamente anonimizados; caso contrário, a reextração permanece local. A
aplicação não detecta nem valida anonimização. A resposta contém o documento
atualizado, incluindo o tipo e os campos reextraídos. O endpoint não altera o
estado de revisão.

### Campos extraídos

`fields` é uma lista de objetos `{ "key", "label", "value" }`, com os campos
opcionais `confidence` (0 a 1) e `source_snippet` quando fornecidos pelo Gemini.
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

`GET /export` gera um único arquivo `.xlsx` em memória. Por padrão, exporta
somente documentos aprovados. Para exportar IDs específicos, informe-os
separados por vírgula; eles precisam existir e corresponder ao status solicitado.
O parâmetro `status` pode ser `approved`, `review`, `rejected` ou `error`.

```text
GET /export?status=approved&ids=<id1>,<id2>
```

Quando todos os documentos têm o mesmo tipo, a planilha contém a aba
`Documentos`. Em exportações com tipos diferentes, é criada uma aba
`Documentos_<tipo>` para cada tipo. Cada uma tem uma linha por documento, com
seu ID, nome do arquivo, data de envio e os campos do schema. Campos de tabela
ganham abas próprias, com uma linha por registro e `documento_id` para relacionar
as linhas à aba correspondente de documentos. As abas de tabela usam JSON
somente na aba principal; nas abas adicionais, os valores ficam em colunas
separadas. A exportação individual por `GET /documents/{id}/export` permanece
disponível. Ambas são transmitidas sem serem salvas em `uploads/`.

### Estados

| API | Tela |
|---|---|
| `review` | Pendente |
| `approved` | Processado / Aprovado |
| `rejected` | Rejeitado |
| `error` | Erro |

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
- Gemini é opcional e não substitui a extração local. O acesso ao modelo e ao
  tier gratuito depende da configuração e da conta Google. Não há detecção
  automática de dados pessoais ou de anonimização.
- A tela de login ainda não possui usuários, política de credenciais, sessões
  ou endpoint de autenticação definidos. O acesso às rotas da API não é
  autenticado e não deve ser exposto publicamente antes de implementar esses
  requisitos.
