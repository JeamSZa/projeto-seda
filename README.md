# S.E.D.A.

Sistema local para extrair, revisar e exportar dados de documentos para planilhas.

**Versão 1.0.0** · **Fluxo:** Enviar → Extrair → Revisar → Exportar

> A extração é assistiva, não validação contábil: confira tudo com o original antes de aprovar ou exportar.

## Recursos

- Interface e API FastAPI servidas pela mesma aplicação.
- Extração principal com Gemini e alternativa local com Tesseract.
- Revisão humana de campos e linhas, lado a lado com o documento.
- Modelos de colunas reutilizáveis, formatos padrão e colunas personalizadas.
- Envio de vários arquivos como lote, com processamento individual.
- Filtros, paginação, histórico, notificações e controle de acesso por papel.
- Exportação dos documentos aprovados para Excel, CSV, JSON e Word.
- Backup verificável de banco SQLite e arquivos enviados.

Após iniciar, acesse:

| Recurso | Endereço |
|---|---|
| Aplicação | <http://127.0.0.1:8000> |
| API interativa | <http://127.0.0.1:8000/docs> |
| Saúde do processo | <http://127.0.0.1:8000/health/live> |
| Prontidão local | <http://127.0.0.1:8000/health/ready> |

## Acesso e segurança

| Papel | Permissões principais |
|---|---|
| `super_admin` | Documentos, modelos, usuários, papéis, senhas temporárias e auditoria |
| `admin` | Todos os documentos e modelos; não administra usuários nem auditoria |
| `user` | Próprios documentos e modelos disponíveis |

As permissões são verificadas no backend. Usuários não recebem senha padrão:
o primeiro Super Admin é criado por um comando interativo. Contas criadas pelo
Super Admin recebem senha temporária e devem trocá-la no primeiro acesso.

## Extração, privacidade e fallback

O padrão é Gemini, configurado em `.env`:

```text
SEDA_LLM_PROVIDER=gemini
SEDA_GEMINI_MODEL=gemini-3.5-flash-lite
SEDA_LLM_DATA_TIER=free
GEMINI_API_KEY=
```

No tier gratuito, o envio ao Gemini exige confirmação de que o documento é
sintético ou devidamente anonimizado. O sistema não detecta nem valida
anonimização. Não envie documentos financeiros reais ao tier gratuito.
Para documentos empresariais reais, avalie os termos do provedor, a política
de privacidade e os requisitos legais antes de habilitar o envio.

O fallback local é acionado sem chave, diante de falhas/indisponibilidade do
Gemini, falta de confirmação ou por escolha do operador. A interface registra
`extraction_source=local_fallback`, o motivo e um aviso de revisão reforçada.

O fallback preserva as colunas que conseguir montar, mas pode produzir células
vazias ou linhas desalinhadas. Revise todos os resultados; o sistema não deve
inventar dados para preencher lacunas. Para operar somente localmente, defina
deliberadamente `SEDA_LLM_PROVIDER=classic`.

O Tesseract lê texto de PDFs quando disponível e aplica OCR em imagens e PDFs
digitalizados. Instale o idioma português (`por`); sem ele, o resultado pode
ficar incompleto. O fallback local é menos preciso que o Gemini em tabelas e
layouts variados.

## Requisitos

- **Windows:** Windows 10/11, Python 3.12+ e navegador atualizado.
- **Linux:** Python 3.12+, `venv` e, para OCR, Tesseract com idioma `por`.
- **Docker:** Docker Engine/Desktop e Docker Compose.
- **Testes de frontend:** Node.js 22+ (não é necessário para executar o app).

O armazenamento padrão é SQLite, sem servidor de banco separado. São aceitos
PDF, JPG, PNG e WebP, até 10 MB por arquivo; PDFs podem ter até 100 páginas.
Imagens são limitadas a 40 megapixels e 12.000 pixels por lado.

## Instalação rápida no Windows

Com Python 3.12+ no `PATH`, execute `instalar-e-iniciar.bat`. O script cria o
ambiente virtual, instala dependências, cria `.env` se não existir, solicita
opcionalmente a chave Gemini, cria o primeiro Super Admin e inicia o app em
<http://127.0.0.1:8000>. Nas próximas vezes, use `iniciar-seda.bat`.

Um `.env` existente não é sobrescrito. Proteja arquivo, banco, uploads e
backups com permissões e criptografia; nunca envie `.env` ao GitHub.

## Instalação manual no Windows

Execute no PowerShell, na raiz do projeto:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item .env.example .env
```

Edite `.env` e preencha `GEMINI_API_KEY`, `SEDA_LLM_DATA_TIER` (`free` ou
`paid`, conforme a conta) e `SEDA_JWT_SECRET`. Gere um segredo JWT forte:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Instale Tesseract OCR com o idioma português. Se não estiver no `PATH`, defina
`TESSERACT_CMD` no `.env`.

Crie o administrador e inicie:

```powershell
.\.venv\Scripts\python.exe -m backend.create_superadmin
.\iniciar-seda.bat
```

Alternativamente, execute `.\.venv\Scripts\python.exe -m uvicorn backend.main:app
--host 127.0.0.1 --port 8000`. Encerre o processo com **Ctrl+C**.

## Linux

Exemplo para Debian/Ubuntu. Instale os pré-requisitos, crie o ambiente e
configure `.env` com chave Gemini, tier e segredo JWT de 32+ caracteres:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-por
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cp .env.example .env
chmod 600 .env
```

Depois de editar `.env`, crie o Super Admin e inicie:

```bash
.venv/bin/python -m backend.create_superadmin
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Com SQLite, opere um único processo/worker e restrinja o acesso à rede.

## Docker

Crie `.env` a partir do exemplo, configure chave, tier e segredo JWT (32+
caracteres) e restrinja as permissões no Linux/macOS com `chmod 600 .env`.

```bash
docker compose up -d --build
docker compose exec seda python -m backend.create_superadmin
```

A aplicação fica em <http://127.0.0.1:8000>, publicada só em `127.0.0.1`.
O contêiner não-root persiste banco e uploads no volume `seda-data`.
`docker compose down` preserva o volume; não use `down -v` sem querer apagar
os dados.

## Uso diário

1. Em **Nova extração**, escolha um tipo padrão, deixe o sistema decidir ou
   selecione um modelo/formato de colunas da empresa.
2. Selecione arquivos, arraste-os para a tela ou use a câmera. PDFs protegidos
   podem ser enviados com senha; ela não é armazenada.
3. Arquivos enviados juntos formam um lote e são processados um por vez.
   No tier gratuito, só confirme envio ao Gemini para conteúdo sintético ou
   anonimizado.
4. Em **Extrações**, filtre por texto, status, lote e origem; revise os dados
   ao lado do documento original e confira linhas destacadas.
5. Aprove ou rejeite após a conferência. Exporte somente documentos aprovados.

O sistema oferece paginação, modelos de colunas, histórico e notificações.
Conflitos de edição são detectados para evitar sobrescrever uma revisão mais
recente.

## Configuração

As configurações ficam no `.env` da raiz. Reinicie o processo após alterá-las.

| Variável | Padrão | Finalidade |
|---|---|---|
| `SEDA_LLM_PROVIDER` | `gemini` | Motor principal: `gemini` ou `classic` |
| `GEMINI_API_KEY` | vazio | Chave da Gemini API |
| `SEDA_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo principal |
| `SEDA_LLM_DATA_TIER` | `free` | Tier declarado: `free` ou `paid` |
| `SEDA_GEMINI_TIMEOUT_SECONDS` | `30` | Timeout por tentativa |
| `SEDA_GEMINI_MAX_RETRIES` | `3` | Tentativas após a chamada inicial |
| `SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS` | `90` | Tempo total da extração |
| `SEDA_GEMINI_BREAKER_FAILURES` | `3` | Falhas para abrir o circuit breaker |
| `SEDA_GEMINI_BREAKER_WINDOW_SECONDS` | `60` | Janela de contagem de falhas |
| `SEDA_GEMINI_BREAKER_COOLDOWN_SECONDS` | `60` | Pausa com circuit breaker aberto |
| `SEDA_GEMINI_FALLBACK_MODEL` | vazio | Modelo Gemini alternativo |
| `SEDA_JWT_SECRET` | obrigatório | Segredo de sessão, mínimo de 32 caracteres |
| `SEDA_JWT_EXPIRE_MINUTES` | `60` | Duração do token |
| `SEDA_DATABASE_PATH` | `backend/app.db` | Caminho do SQLite |
| `SEDA_UPLOAD_DIR` | `backend/uploads` | Diretório dos arquivos |
| `TESSERACT_CMD` | automático | Caminho do executável Tesseract |
| `SEDA_CORS_ORIGINS` | origens locais | Origens permitidas, separadas por vírgula; sem `*` |
| `SEDA_RETENTION_DAYS` | `0` | Retenção; `0` desliga a limpeza automática |

No Docker, o Compose fixa o banco e os uploads em `/data/app.db` e
`/data/uploads`.

## Dados e backup

Banco e uploads **não são criptografados pela aplicação**. Restrinja acesso
ao diretório e mantenha disco/volume e backups criptografados. Uma cópia
processável de PDF protegido pode ser armazenada sem a senha; a senha informada
nunca é persistida.

Backup e restauração pela CLI:

```bash
python -m backend.backup criar backups/seda.zip
python -m backend.backup verificar backups/seda.zip
python -m backend.backup restaurar backups/seda.zip --confirmar-restauracao
```

O ZIP contém cópia consistente do SQLite, uploads e manifesto SHA-256; não
inclui `.env`. Guarde `.env` separadamente. Banco e uploads precisam vir do
mesmo backup. Pare o serviço antes de restaurar e faça backup do estado atual.

No Docker, os dados persistem no volume `seda-data`. Não o remova sem backup.
Teste periodicamente a restauração em uma cópia separada.

## Diagnóstico e atualização

- `/health/live`: o processo responde.
- `/health/ready`: banco e pasta de uploads estão prontos.
- `/system/status`: diagnóstico detalhado autenticado, sem segredos.

Problemas comuns:

- **JWT inválido ao iniciar:** configure `SEDA_JWT_SECRET` com 32+ caracteres.
- **Gemini indisponível:** confira chave, modelo, tier, cota, rede e logs; pode
  haver fallback local.
- **Campos vazios no fallback:** confira Tesseract e idioma `por`; OCR depende
  da qualidade e resolução do documento.
- **Conflito ao salvar:** recarregue, compare com a versão atual e tente salvar.
- **Docker não sobe:** confira `docker compose ps`, `docker compose logs seda`
  e as variáveis do `.env`.
- **Porta ocupada:** encerre o processo antigo ou configure outra porta.

Para atualizar: faça backup do banco, uploads e `.env`; pare o processo;
atualize os arquivos sem sobrescrever dados; reinstale dependências ou execute
`docker compose up -d --build`; verifique `/health/ready` e teste com documento
sintético. Consulte o [CHANGELOG](./CHANGELOG.md).

Não exponha o serviço diretamente à internet sem configurar HTTPS, proxy,
autenticação, backups e monitoramento. A configuração padrão é para uso local
ou rede interna controlada.

## Testes

No PowerShell, na raiz do projeto (instale antes `backend\requirements-dev.txt`
se ainda não tiver as dependências de desenvolvimento):

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m ruff format --check backend
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
Get-ChildItem frontend\js\*.js | ForEach-Object { node --check $_.FullName; if ($LASTEXITCODE -ne 0) { throw "Falha: $($_.Name)" } }
node --test frontend\tests\review-smoke.test.mjs
```

O smoke test do frontend usa DOM mínimo e API falsa; não substitui teste visual
em navegador. A CI verifica Python 3.12 e Node.js 22 em Windows e Ubuntu.

## Limitações

- Voltado a instalação local ou servidor interno, não a SaaS multi-inquilino.
- SQLite e circuit breaker em memória pressupõem uma única instância/processo.
- Lotes grandes são processados no fluxo de envio; não há fila distribuída.
- A confiança do Gemini não é probabilidade calibrada.
- Schemas documentais precisam ser validados com layouts representativos.
- O fallback local pode ser significativamente menos preciso em tabelas.
- A aplicação não criptografa banco nem uploads.

## Estrutura

```text
.
├── backend/                  API, autenticação, extração, testes e ferramentas
│   └── API.md                referência de endpoints
├── frontend/                 interface e smoke tests
├── .env.example              modelo de configuração
├── Dockerfile
├── docker-compose.yml
├── instalar-e-iniciar.bat    instalação e inicialização no Windows
├── iniciar-seda.bat          inicialização no Windows
└── CHANGELOG.md
```

Consulte [backend/API.md](./backend/API.md) para endpoints, parâmetros e
códigos de resposta.
