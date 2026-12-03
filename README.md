# S.E.D.A.

**S.E.D.A.** é uma aplicação web para receber
documentos financeiros, extrair informações iniciais, permitir a conferência
manual dos dados e acompanhar o estado de processamento dos documentos.

O projeto reúne uma interface web estática e uma API local. O backend aceita
PDF, JPG e PNG, armazena os arquivos e seus metadados, e disponibiliza os dados
para consulta e exportação em Excel.

> **Importante:** a extração automática é apenas um auxílio. Os campos devem ser
> conferidos por uma pessoa antes de serem considerados corretos.

## Funcionalidades

- **Documentos:** envio, listagem, consulta e exclusão de documentos.
- **Extração inicial:** leitura do texto de PDFs e OCR de documentos digitalizados
  ou imagens, quando o Tesseract está disponível.
- **Tipos documentais:** classificação automática opcional e schemas provisórios
  para extrato bancário, informe de rendimentos, nota de corretagem e documentos
  genéricos.
- **Conferência:** edição dos campos extraídos e aprovação ou rejeição do
  documento, com opção de alterar o tipo e reextrair, revisar confiança e
  consultar trechos de origem.
- **Indicadores:** contadores de documentos por status na tela de documentos.
- **Exportação:** planilha Excel individual ou exportação em lote dos documentos
  aprovados, com abas próprias para tipos e tabelas.
- **Persistência local:** metadados em SQLite e arquivos em `backend/uploads/`.

Os campos reconhecidos incluem nome do cliente, CPF/CNPJ, período, valor total,
instituição financeira e observações. O texto extraído também pode ser
consultado. Valores não encontrados ficam vazios para preenchimento manual.

## Tecnologias

- **Frontend:** HTML, CSS e JavaScript; Bootstrap e Bootstrap Icons são
  carregados por CDN.
- **Backend:** Python, FastAPI e Uvicorn.
- **Dados:** SQLite.
- **Documentos e extração:** PyMuPDF, Pillow e pytesseract/Tesseract.
- **Extração opcional com IA:** Google GenAI SDK (`google-genai`) e Gemini API.
- **Exportação:** pandas e openpyxl.

## Requisitos

- Python instalado.
- Versão atual do Google Chrome ou Mozilla Firefox. Abra o frontend pelo servidor
  local indicado abaixo, não diretamente pelo arquivo HTML.
- Acesso à internet para carregar Bootstrap, ícones e fontes externas usados
  pela interface.
- **Opcional:** Tesseract OCR com o idioma português (`por`) para fazer OCR de
  imagens e PDFs digitalizados. PDFs que já contêm texto selecionável podem ser
  lidos sem o Tesseract.

## Como executar localmente

Execute os comandos a partir da raiz do projeto.

### 1. Criar o ambiente e instalar dependências

No PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Iniciar a API

Em um terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

A API ficará disponível em `http://localhost:8000`. A documentação interativa
do FastAPI fica em `http://localhost:8000/docs`.

### 3. Servir a interface

Em outro terminal, também na raiz do projeto:

```powershell
python -m http.server 5500 --directory frontend
```

Abra `http://localhost:5500/documentos.html` para enviar e consultar documentos.
Use o menu para abrir a conferência; a exportação está disponível como ação na
lista e na própria conferência. O acesso demonstrativo permanece disponível em
`http://localhost:5500/index.html` e não autentica usuários.

Para encerrar cada serviço, pressione `Ctrl+C` no terminal correspondente.

## Configuração do OCR

Instale o Tesseract OCR e o pacote de idioma português (`por`). Ao iniciar, a
API procura o comando no `PATH` e também nos locais comuns de instalação do
Windows, incluindo `C:\Program Files\Tesseract-OCR\tesseract.exe`. O log da API
informa o executável encontrado e os idiomas disponíveis.

Se o Tesseract estiver instalado em outro local, defina `TESSERACT_CMD` no
terminal que iniciará a API:

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Depois de alterar a instalação ou essa variável, reinicie a API. Documentos
enviados anteriormente não são processados novamente automaticamente; envie-os
de novo para executar o OCR com a configuração atual. Se o Tesseract ou o idioma
não estiver disponível, os uploads continuam sendo salvos como pendentes e os
campos poderão ser preenchidos manualmente na conferência.

## Extração opcional com Gemini

O provedor padrão continua sendo a extração clássica local. Para habilitar o
Gemini, copie `.env.example` para `.env`, informe uma chave de API e ajuste
`SEDA_LLM_PROVIDER=gemini`. O backend carrega `.env` da raiz do projeto; variáveis
definidas no processo têm precedência. Reinicie a API após alterar a configuração.

```powershell
Copy-Item .env.example .env
```

Configurações disponíveis:

| Variável | Padrão | Finalidade |
|---|---|---|
| `SEDA_LLM_PROVIDER` | `classic` | `classic` ou `gemini`. |
| `GEMINI_API_KEY` | vazio | Chave da Gemini API; não a compartilhe nem a versione. |
| `SEDA_GEMINI_MODEL` | `gemini-3.8-flash` | Modelo solicitado; não há troca automática para modelos pagos. |
| `SEDA_LLM_DATA_TIER` | `free` | Tier configurado (`free` ou `paid`); a aplicação não consegue verificar o faturamento da conta. |
| `SEDA_GEMINI_TIMEOUT_SECONDS` | `30` | Timeout por tentativa, de 1 a 300 segundos. |

O formulário inclui uma confirmação explícita para o tier gratuito. Sem marcar
essa opção, o arquivo não é enviado ao Gemini e permanece no fluxo local. Marque
somente para arquivos sintéticos ou devidamente anonimizados; o sistema não
detecta nem verifica anonimização. Os termos oficiais informam que conteúdo
enviado por serviços gratuitos pode ser usado para melhorar produtos e analisado
por revisores humanos, e orientam a não enviar dados sensíveis, confidenciais ou
pessoais. Consulte os
[termos da Gemini API](https://ai.google.dev/gemini-api/docs/terms) antes de
habilitar o serviço. Mesmo no tier pago, avalie os requisitos de privacidade e
proteção de dados aplicáveis.

A documentação oficial lista
[`gemini-3.8-flash`](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash)
como estável, com entrada de PDF e imagem e suporte a saída estruturada; a
[tabela de preços](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash)
atualmente lista o modelo como gratuito no Free Tier. A quota, a região e o
acesso efetivo ainda dependem da conta/projeto e podem mudar; configure
`SEDA_LLM_DATA_TIER` conforme o projeto real. Uma chave ausente, falha ou modelo
indisponível usa a extração local e registra um aviso sanitizado, sem trocar
para um modelo pago. O backend usa o modo stateless da Interactions API e não
grava conteúdo do arquivo nos logs. As estimativas de confiança são fornecidas
pelo modelo e não são probabilidades calibradas; sempre confira os dados
extraídos.

## Tipos documentais e reextração

Os schemas disponíveis inicialmente são **provisórios** e devem ser validados
com a empresa antes de uso operacional. `generico` mantém os seis campos
anteriores; `extrato_bancario`, `informe_rendimentos` e `nota_corretagem`
apresentam campos específicos, incluindo listas de lançamentos para os tipos
que usam tabelas. A classificação automática só acontece quando Gemini está
habilitado e autorizado pelas regras de privacidade; no fluxo local, o tipo
inicial é `generico`.

Na conferência, selecione outro tipo e use **Aplicar tipo e reextrair** para
processar novamente um documento pendente. Se o tier configurado for gratuito,
a mesma confirmação explícita exigida no upload será necessária antes de
enviar o arquivo ao Gemini. Sem confirmação, a extração local é usada para o
tipo escolhido. A aplicação não detecta nem valida anonimização.

Os valores de tabela são armazenados em `fields_json` como listas de objetos,
um objeto por linha. Campos `confidence` e `source_snippet` são opcionais;
clientes antigos podem continuar enviando somente `key`, `label` e `value`.

Na conferência, os campos com confiança abaixo de `0.8` aparecem primeiro e
destacados, junto com a confiança e o trecho de origem quando disponíveis. O
limite é definido pela constante `LOW_CONFIDENCE_THRESHOLD` no frontend. A
aprovação fica bloqueada até que cada campo destacado seja editado ou marcado
como conferido; isso permite confirmar um valor sem alterá-lo. O método usado
(IA ou extração local) e mensagens de OCR também aparecem na tela.

Na tela Documentos, marque um ou mais documentos aprovados e escolha
**Exportar selecionados**. `GET /export` também exporta todos os aprovados por
padrão; aceita IDs separados por vírgula e um filtro `status` explícito. Uma
planilha de um único tipo usa a aba `Documentos`; para vários tipos, há uma aba
por tipo. Os campos de tabela também são normalizados em abas próprias e ligados
às linhas de documentos por `documento_id`. As exportações individual e em lote
são geradas em memória e não ficam acumuladas em `backend/uploads/`.

## Fluxo básico

1. Envie um PDF, JPG ou PNG na tela de documentos.
2. A API valida o formato e o tamanho, salva o arquivo e, se Gemini estiver
   configurado e autorizado, classifica o documento e extrai os campos do
   schema correspondente. Caso contrário, usa a extração local.
3. O documento aparece como **Pendente** (`review`); revise os campos do tipo
   identificado ou escolha outro tipo e reextraia.
4. Edite as informações necessárias e aprove ou rejeite o documento.
5. Acompanhe os totais por status na tela de documentos e exporte documentos
   individualmente ou selecione vários aprovados para gerar uma planilha única.

O limite de upload é **10 MB por arquivo**. A exclusão de um documento também
remove o registro e o arquivo original.

## Desenvolvimento, testes e avaliação

As dependências de produção estão fixadas em `backend/requirements.txt`.
Para instalar também a dependência usada pelo cliente de testes:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
```

Para avaliar a extração clássica local, crie um JSONL com um registro por linha
e campos `text` e `expected`. Use somente texto sintético ou devidamente
anonimizado; a aplicação não detecta nem valida anonimização. Por exemplo:

```json
{"text":"Nome: CLIENTE TESTE\nValor total: R$ 1.234,56","expected":{"cliente":"CLIENTE TESTE","valor_total":"1234.56"}}
```

Execute a avaliação com confirmação explícita:

```powershell
.\.venv\Scripts\python.exe -m backend.evaluate_extraction --confirm-anonymized caminho\para\avaliacao.jsonl
```

O script é local, não chama provedores de IA e imprime somente métricas
agregadas; valores do conjunto não são incluídos no relatório.

## Estrutura do projeto

```text
.
├── .env.example            # Modelo de configuração local (sem segredos)
├── backend/
│   ├── main.py              # Montagem da aplicação FastAPI
│   ├── config.py            # Configuração de ambiente e Tesseract
│   ├── database.py          # Persistência e serialização
│   ├── file_validation.py   # Validação de PDF e imagem
│   ├── models.py            # Modelos de entrada da API
│   ├── routes/              # Rotas de documentos, exportação e dashboard
│   ├── API.md               # Referência dos endpoints e execução local
│   ├── requirements.txt     # Dependências de produção com versões fixas
│   ├── requirements-dev.txt # Dependência adicional para testes
│   ├── evaluate_extraction.py # Avaliação local com dados anonimizados
│   ├── tests/               # Testes de API, extração e avaliação
│   ├── app.db               # Banco SQLite local (gerado em execução)
│   └── uploads/             # Arquivos enviados
└── frontend/
    ├── index.html          # Tela de acesso demonstrativa
    ├── documentos.html     # Upload e listagem de documentos
    ├── conferencia.html    # Conferência e edição dos dados
    ├── _arquivado/         # Telas antigas preservadas para trabalhos futuros
    ├── css/                # Estilos compartilhados e das telas ativas
    └── js/                 # Navegação, integração com a API e lógica da interface
```

O banco e os uploads são locais e estão excluídos do Git pelo `.gitignore`.
Mantenha cópias de segurança fora do repositório se precisar preservar esses
dados.

## API e configurações

A referência dos endpoints está em [`backend/API.md`](backend/API.md). A API
usa `http://localhost:8000` por padrão. O frontend permite substituir essa URL
definindo `window.SEDA_API_BASE_URL` antes de carregar `frontend/js/api.js`.

Variáveis de ambiente opcionais:

| Variável | Finalidade |
|---|---|
| `TESSERACT_CMD` | Caminho do executável Tesseract, se não estiver no `PATH`. |
| `SEDA_DATABASE_PATH` | Caminho alternativo para o banco SQLite. |
| `SEDA_UPLOAD_DIR` | Pasta alternativa para os arquivos enviados. |
| `SEDA_CORS_ORIGINS` | Origens permitidas pelo CORS, separadas por vírgula. |
| `SEDA_LLM_PROVIDER`, `GEMINI_API_KEY` | Ativação opcional do provedor Gemini. |
| `SEDA_GEMINI_MODEL`, `SEDA_LLM_DATA_TIER`, `SEDA_GEMINI_TIMEOUT_SECONDS` | Modelo, tier declarado e timeout do Gemini. |

No PowerShell, por exemplo:

```powershell
$env:SEDA_CORS_ORIGINS = 'http://localhost:5500,http://127.0.0.1:5500'
```

## Limitações e segurança

- A leitura automática usa padrões comuns e pode não reconhecer corretamente
  todos os documentos. Sempre confira os dados.
- A tela de acesso ainda não autentica usuários; não há contas, sessões ou
  recuperação de senha implementadas.
- As rotas da API não exigem autenticação. **Não exponha o serviço publicamente**
  nem use dados sensíveis em uma implantação real sem implementar controles de
  acesso e as medidas de segurança necessárias.

## Trabalhos futuros

As telas abaixo foram arquivadas em `frontend/_arquivado/` para reduzir o fluxo
principal do MVP. Poderão ser reavaliadas quando houver necessidade funcional:

- **Dashboard:** gráficos, atividade mensal e documentos recentes.
- **Histórico:** consulta e filtros de processamentos.
- **Relatórios:** indicadores e consultas detalhadas.
- **Configurações:** preferências, dados de perfil e informações do sistema.
