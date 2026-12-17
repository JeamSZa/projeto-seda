# S.E.D.A.

O **S.E.D.A.** é um sistema local para empresas extraírem dados de documentos,
revisarem os valores ao lado do arquivo original e exportarem o resultado para
planilha ou outros formatos tabulares.

**Versão atual: 1.0.0.** Consulte o [CHANGELOG](./CHANGELOG.md) para ver as
mudanças de cada versão.

O fluxo principal é:

**Enviar → Extrair → Revisar → Exportar**

O **Gemini é o motor principal de extração**. Se ele estiver indisponível,
falhar ou não puder ser usado por falta de confirmação de privacidade no tier
gratuito, a leitura local com Tesseract assume como contingência e o documento
é marcado como `extraction_source=local_fallback`, com aviso para revisão
reforçada.

> A extração automática é assistiva, não uma validação contábil. Nenhum
> documento deve ser aprovado ou exportado sem conferência humana.

## Sumário

- [Como o sistema é organizado](#como-o-sistema-é-organizado)
- [Papéis de acesso](#papéis-de-acesso)
- [Gemini, privacidade e fallback local](#gemini-privacidade-e-fallback-local)
- [Requisitos](#requisitos)
- [Instalação no Windows](#instalação-no-windows)
- [Instalação no Linux](#instalação-no-linux)
- [Instalação com Docker](#instalação-com-docker)
- [Primeiro Super Admin](#primeiro-super-admin)
- [Uso diário](#uso-diário)
- [Configuração](#configuração)
- [Dados, backup e restauração](#dados-backup-e-restauração)
- [Operação e diagnóstico](#operação-e-diagnóstico)
- [Atualização](#atualização)
- [Testes](#testes)
- [Limitações](#limitações)
- [Estrutura do projeto](#estrutura-do-projeto)

## Como o sistema é organizado

A interface e a API são servidas pelo mesmo processo FastAPI, na mesma origem:

- Interface: <http://127.0.0.1:8000>
- Documentação interativa da API: <http://127.0.0.1:8000/docs>
- Saúde do processo: <http://127.0.0.1:8000/health/live>
- Prontidão da aplicação: <http://127.0.0.1:8000/health/ready>

Não é necessário iniciar um segundo servidor para o frontend.

O menu principal é enxuto:

1. **Nova extração** — enviar um arquivo ou lote e definir como extrair.
2. **Extrações** — acompanhar pendências, revisar e exportar.
3. **Modelos** — reutilizar conjuntos de colunas.
4. **Equipe** — usuários e acessos, conforme o papel.
5. **Histórico** — documentos e processamentos anteriores.
6. **Configurações** — conta, senha e informações do sistema.

Notificações ficam no cabeçalho, sem ocupar uma área principal do menu.
Na tela de nova extração, é possível selecionar arquivos ou fotografar um
documento com a câmera do dispositivo. Os arquivos enviados juntos formam uma
fila processada um por vez.

### Lotes

Arquivos enviados juntos compartilham um `batch_id`. O lote permite localizar,
revisar e exportar os documentos relacionados sem perder a identidade de cada
arquivo. A listagem de documentos possui paginação e filtros por texto,
status, lote, tipo, modo de extração e origem da extração.

### Revisão e concorrência

Na revisão, os campos podem ser corrigidos antes da aprovação. Campos de
baixa confiança devem ser confirmados explicitamente. Em tabelas, a
confiança e o trecho de origem são guardados **por linha** (`row_meta`): a
linha duvidosa aparece destacada com seu percentual e seu trecho, e precisa
ser confirmada individualmente — a confiança do campo é a da pior linha,
não uma média que esconderia o problema. Editar uma linha marca só aquela
linha como manual. Cada documento possui
uma `version`; ao salvar, o cliente envia `expected_version`. Se outra pessoa
tiver alterado o documento nesse intervalo, a API retorna conflito em vez de
sobrescrever silenciosamente a alteração mais recente.

O documento original pode ser ampliado e percorrido por página durante a
revisão. Quando há um trecho de origem, ele pode ser localizado no documento
para ajudar na conferência.

## Papéis de acesso

| Papel | Uso previsto | Acesso principal |
|---|---|---|
| `super_admin` | Responsável pelo sistema | Todos os documentos, modelos, usuários, papéis, senhas temporárias e auditoria |
| `admin` | Gestor da operação | Todos os documentos e modelos; não administra usuários nem auditoria |
| `user` | Usuário comum | Somente os próprios documentos; pode usar modelos disponíveis |

As permissões são verificadas no backend. Esconder um botão na interface não é
a barreira de segurança.

Usuários criados pelo Super Admin recebem senha temporária e precisam trocá-la
no primeiro acesso. O sistema não cria usuário nem senha padrão.

## Gemini, privacidade e fallback local

### Motor principal

Por padrão:

```text
SEDA_LLM_PROVIDER=gemini
SEDA_GEMINI_MODEL=gemini-3.5-flash-lite
SEDA_LLM_DATA_TIER=free
```

Informe a chave em `GEMINI_API_KEY` no arquivo `.env`. Declare em
`SEDA_LLM_DATA_TIER` o tier real da conta (`free` ou `paid`); a aplicação não
consegue verificar faturamento nem cota diretamente na conta Google.

### Tier gratuito

No tier gratuito, o envio ao Gemini exige confirmação explícita de que o
documento é sintético ou devidamente anonimizado. O S.E.D.A. não detecta nem
valida anonimização.

Não envie documentos financeiros reais de clientes ou da empresa ao tier
gratuito. Para uso empresarial com documentos reais, configure uma conta paga
e avalie os termos, a política de privacidade e os requisitos legais aplicáveis
antes de habilitar o envio.

Sem a confirmação no tier gratuito, o arquivo não é enviado ao Gemini e a
extração local assume como fallback.

### Quando o Tesseract substitui o Gemini

A leitura local/Tesseract é usada quando:

- a chave não está configurada;
- o Gemini está indisponível, limitado, lento demais ou retorna erro;
- o circuit breaker está aberto após falhas repetidas;
- falta a confirmação de privacidade exigida no tier gratuito;
- o operador escolhe explicitamente reextrair localmente.

Nesses casos, o documento recebe:

- `extraction_source=local_fallback`;
- `fallback_reason` com o motivo registrado;
- aviso visível na interface e nas notificações.

Nos modos de **colunas personalizadas** (`custom`) e **colunas sugeridas**
(`auto`), o fallback é degradado. Ele preserva as colunas e linhas que
consegue montar para revisão manual, mas não equivale à interpretação do
Gemini: células podem ficar vazias, linhas podem vir desalinhadas e valores
precisam de conferência completa. O sistema não deve inventar dados para
preencher lacunas.

Se a empresa quiser operar somente localmente, defina deliberadamente:

```text
SEDA_LLM_PROVIDER=classic
```

O modo local é uma escolha deliberada; o padrão atual continua sendo Gemini.
Com `classic`, a qualidade tende a ser menor, principalmente em tabelas,
layouts variados e colunas livres.

### Tesseract

O fallback local usa texto selecionável de PDF quando disponível e Tesseract
OCR em português para imagens e PDFs digitalizados. Sem Tesseract ou sem o
idioma `por`, documentos digitalizados podem ficar com poucos campos ou vazios
para preenchimento manual.

## Requisitos

Escolha uma forma de instalação:

- **Windows:** Windows 10/11, Python 3.12 ou superior e navegador atualizado.
  Tesseract com idioma português é recomendado para o fallback.
- **Linux:** Python 3.12 ou superior, `venv` e Tesseract com idioma português.
- **Docker:** Docker Engine/Desktop com Docker Compose. Python e Tesseract já
  estão na imagem.

Para executar os testes do frontend localmente, instale também Node.js 22 ou
superior. Node.js não é necessário para executar a aplicação.

O banco é SQLite e não exige servidor separado. Para usar o Gemini, a máquina
precisa de acesso à internet e de uma chave válida.

Formatos aceitos: PDF, JPG, PNG e WebP, até **10 MB por arquivo**. PDFs
podem ter até 100 páginas. Imagens são limitadas a 40 megapixels e 12.000
pixels por lado. PDFs protegidos podem ser abertos com a senha informada no
envio; a senha não é armazenada. Uma cópia processável do arquivo fica no
armazenamento local, por isso o disco e os backups também precisam de proteção.

## Instalação no Windows

### Jeito rápido (recomendado): um clique

Com o Python 3.12 ou superior instalado (marcando **Add python.exe to
PATH**), dê dois cliques em **`instalar-e-iniciar.bat`**. Ele cria o ambiente
virtual, instala as dependências, gera o `.env` com um segredo JWT forte
automaticamente, pede a chave do Gemini (opcional — Enter pula e o sistema
usa o fallback local/Tesseract até você preencher), cria o primeiro Super
Admin se ainda não existir e já inicia o S.E.D.A. em
<http://127.0.0.1:8000>. Um `.env` existente nunca é alterado. Nas próximas
vezes, use direto o `iniciar-seda.bat`.

### Jeito manual

Execute os comandos no PowerShell, na pasta raiz do projeto.

### 1. Criar o ambiente e instalar dependências

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Instalar o Tesseract

Instale o Tesseract OCR para Windows incluindo o idioma **Portuguese (`por`)**.
Depois reinicie o terminal. O backend procura o executável no `PATH` e em
locais comuns, como `C:\Program Files\Tesseract-OCR\tesseract.exe`.

Se ele estiver em outro caminho, configure no `.env`:

```text
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

### 3. Criar o `.env`

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env
```

No `.env`, preencha pelo menos:

```text
SEDA_LLM_PROVIDER=gemini
GEMINI_API_KEY=<redacted>
SEDA_LLM_DATA_TIER=free
SEDA_JWT_SECRET=<redacted>
```

Use `paid` em `SEDA_LLM_DATA_TIER` somente se a chave pertencer realmente a
uma conta paga. Nunca envie o `.env` por chat, e-mail ou commit.

### 4. Criar o primeiro Super Admin

```powershell
.\.venv\Scripts\python.exe -m backend.create_superadmin
```

### 5. Iniciar

```powershell
.\iniciar-seda.bat
```

O iniciador verifica `.venv` e `.env`, sobe um único processo, aguarda alguns
segundos e abre <http://127.0.0.1:8000>. Para encerrar, pressione **Ctrl+C**
na janela do S.E.D.A.

Também é possível iniciar manualmente:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## Instalação no Linux

Os comandos abaixo são para Debian/Ubuntu. Em outra distribuição, instale os
pacotes equivalentes de Python 3.12, `venv` e Tesseract em português.

### 1. Instalar pré-requisitos

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-por
python3 --version
```

Confirme que a versão é 3.12 ou superior. Se a distribuição fornecer uma versão
anterior, instale Python 3.12 por outro meio antes de continuar.

### 2. Criar o ambiente e instalar dependências

Na pasta raiz do projeto:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
```

### 3. Criar o `.env`

```bash
cp .env.example .env
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edite `.env` e preencha `GEMINI_API_KEY`, `SEDA_LLM_DATA_TIER` e
`SEDA_JWT_SECRET`. Restrinja a leitura do arquivo ao usuário do serviço:

```bash
chmod 600 .env
```

### 4. Criar o primeiro Super Admin e iniciar

```bash
.venv/bin/python -m backend.create_superadmin
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Abra <http://127.0.0.1:8000>. Para uso contínuo em servidor local, execute o
processo por um gerenciador de serviços da distribuição, mantendo um único
worker enquanto o banco for SQLite.

## Instalação com Docker

### 1. Criar o `.env`

No Windows PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

No Linux/macOS:

```bash
cp .env.example .env
chmod 600 .env
```

Preencha `GEMINI_API_KEY`, `SEDA_LLM_DATA_TIER` e um `SEDA_JWT_SECRET`
aleatório com pelo menos 32 caracteres.

### 2. Construir e iniciar

```bash
docker compose up -d --build
docker compose ps
```

A interface fica em <http://127.0.0.1:8000>. O Compose publica a porta somente
em `127.0.0.1`, para não expor o sistema à rede local por acidente.

O contêiner executa como usuário não-root e grava dados persistentes no volume
`seda-data`:

- banco: `/data/app.db`;
- uploads: `/data/uploads`.

### 3. Criar o primeiro Super Admin

Com o serviço em execução:

```bash
docker compose exec seda python -m backend.create_superadmin
```

Se o serviço ainda não estiver em execução, use:

```bash
docker compose run --rm seda python -m backend.create_superadmin
docker compose up -d
```

### Comandos úteis

```bash
docker compose logs -f seda
docker compose restart seda
docker compose down
```

`docker compose down` não apaga o volume. Não use `docker compose down -v`
sem backup: essa opção remove os dados persistentes.

## Primeiro Super Admin

O primeiro usuário é criado interativamente:

```bash
python -m backend.create_superadmin
```

Use o Python do `.venv` na instalação local ou `docker compose exec` no Docker,
conforme os exemplos acima. O comando pede nome, e-mail e senha. Não existe
credencial padrão.

Depois do primeiro acesso, o Super Admin cria administradores e usuários comuns
na área **Equipe**. Guarde a senha do Super Admin em cofre de senhas e mantenha
pelo menos uma conta Super Admin ativa.

## Uso diário

1. Em **Nova extração**, escolha o formato em **O que você está enviando?**:
   - **Deixar o sistema decidir** para identificar colunas e lançamentos;
   - **Extrato bancário**, **Nota / cupom**, **Recibo** ou **Fatura** para
     começar com colunas adequadas a cada tipo;
   - **Formato da empresa…** para usar um formato salvo ou definir colunas
     próprias e escolher entre vários lançamentos ou um resumo por documento.
2. Selecione arquivos, arraste-os para a tela ou use a câmera. Vários arquivos
   enviados juntos formam um lote e são processados um por vez. Para PDFs
   protegidos, use **Meu PDF tem senha**; a senha é aplicada ao envio e não
   fica armazenada.
3. Se a conta Gemini for gratuita, confirme somente para documentos sintéticos
   ou anonimizados. Sem confirmação, o arquivo não é enviado ao Gemini e o
   fallback local será usado.
4. Acompanhe a fila e o progresso da extração. Na revisão, compare os dados com
   o original, localize trechos de origem, amplie o documento quando necessário
   e corrija ou confirme os itens destacados.
5. Depois da conferência, aprove ou rejeite o documento. É possível reextrair
   quando necessário; alterações concorrentes são detectadas para evitar
   sobrescrever uma revisão mais recente.
6. Exporte os documentos aprovados em Excel. Conforme o tipo de extração e a
   seleção, também há exportação em CSV, JSON e Word (`.docx`).

Na tela **Extrações**, é possível filtrar e paginar documentos por texto,
status, lote, tipo e origem da extração, além de excluir vários documentos
selecionados de uma vez.

Se aparecer o aviso de fallback local, trate o resultado como rascunho de OCR:
revise todas as linhas e considere reextrair com Gemini quando ele voltar.
Se a API rejeitar a solicitação, o aviso do documento e a saída do processo
mostram o detalhe retornado pela API, com a chave omitida.

## Configuração

As configurações ficam no `.env` da raiz. Reinicie o processo após alterá-lo.

| Variável | Padrão | Descrição |
|---|---|---|
| `SEDA_LLM_PROVIDER` | `gemini` | Motor principal: `gemini` ou `classic` somente local |
| `GEMINI_API_KEY` | vazio | Chave da Gemini API |
| `SEDA_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo principal |
| `SEDA_LLM_DATA_TIER` | `free` | Tier declarado: `free` ou `paid` |
| `SEDA_GEMINI_TIMEOUT_SECONDS` | `30` | Timeout por tentativa |
| `SEDA_GEMINI_MAX_RETRIES` | `3` | Novas tentativas após a chamada inicial |
| `SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS` | `90` | Orçamento total da extração |
| `SEDA_GEMINI_BREAKER_FAILURES` | `3` | Falhas para abrir o circuit breaker |
| `SEDA_GEMINI_BREAKER_WINDOW_SECONDS` | `60` | Janela de contagem das falhas |
| `SEDA_GEMINI_BREAKER_COOLDOWN_SECONDS` | `60` | Pausa com breaker aberto |
| `SEDA_GEMINI_FALLBACK_MODEL` | vazio | Modelo Gemini alternativo opcional |
| `SEDA_JWT_SECRET` | obrigatório | Segredo de sessão, mínimo de 32 caracteres |
| `SEDA_JWT_EXPIRE_MINUTES` | `60` | Duração do token de acesso |
| `SEDA_DATABASE_PATH` | `backend/app.db` | Caminho do SQLite |
| `SEDA_UPLOAD_DIR` | `backend/uploads` | Pasta dos arquivos enviados |
| `TESSERACT_CMD` | automático | Caminho do executável do Tesseract |
| `SEDA_CORS_ORIGINS` | origens locais 5500/8000 | Origens permitidas separadas por vírgula; sem wildcard |
| `SEDA_RETENTION_DAYS` | `0` (desligado) | Remove na inicialização documentos mais antigos que N dias |

No Docker, `SEDA_DATABASE_PATH` e `SEDA_UPLOAD_DIR` são fixados pelo Compose
para `/data/app.db` e `/data/uploads`, mesmo que o `.env` contenha outros
valores.

## Dados, backup e restauração

### Proteção do armazenamento

Banco e uploads **não são criptografados pela aplicação**. Para documentos
financeiros reais, trate isso como requisito operacional:

- instale em disco/volume criptografado (BitLocker no Windows, LUKS no
  Linux) e restrinja as permissões da pasta do projeto aos usuários da
  operação;
- guarde backups em mídia criptografada ou cofre com criptografia — o ZIP
  de backup contém os documentos;
- PDF protegido por senha gera uma cópia local processável **sem a senha**
  (a senha informada não é armazenada); essa cópia tem a mesma proteção do
  restante do armazenamento;
- defina uma retenção: `SEDA_RETENTION_DAYS=365`, por exemplo, remove na
  inicialização documentos enviados há mais de 365 dias (arquivo, registro
  e notificações), com registro em auditoria. O padrão `0` desliga a
  limpeza;
- o tier do Gemini (`SEDA_LLM_DATA_TIER`) é uma declaração do operador: o
  sistema não verifica o plano da conta Google. Declare o tier real.

### Backup pela linha de comando

```bash
python -m backend.backup criar backups/seda-2026-12-15.zip
python -m backend.backup verificar backups/seda-2026-12-15.zip
python -m backend.backup restaurar backups/seda-2026-12-15.zip --confirmar-restauracao
```

`criar` gera um ZIP com cópia consistente do SQLite (sem precisar parar o
serviço), os uploads e um manifesto com hashes SHA-256; o `.env` nunca
entra. `verificar` confere hashes e a integridade do banco. Para
`restaurar`, pare o serviço antes e faça um backup do estado atual.

Um backup completo precisa preservar juntos:

- banco SQLite;
- pasta de uploads;
- `.env`, guardado separadamente e com acesso restrito.

Banco e uploads precisam corresponder um ao outro. Não copie apenas um deles.

### Instalação local

Pare o S.E.D.A. antes de copiar os arquivos. Com os caminhos padrão, copie:

```text
backend/app.db
backend/app.db-wal        (se existir)
backend/app.db-shm        (se existir)
backend/uploads/
.env                      (em local seguro separado)
```

Se `SEDA_DATABASE_PATH` ou `SEDA_UPLOAD_DIR` apontarem para outro local, copie
os caminhos configurados.

Para restaurar, pare o processo, substitua banco e uploads pelo conjunto do
mesmo backup, restaure o `.env` correspondente e inicie novamente. Teste a
restauração periodicamente em uma cópia separada.

### Docker

Pare o serviço para o SQLite ficar consistente e gere um arquivo do volume:

```bash
docker compose stop seda
docker compose run --rm --no-deps seda tar -czf - -C /data . > seda-data-backup.tgz
docker compose up -d
```

Guarde também uma cópia segura do `.env`, fora do arquivo de dados se ele for
compartilhado com terceiros.

Para restaurar em um volume vazio ou após confirmar que os dados atuais podem
ser substituídos:

```bash
docker compose stop seda
cat seda-data-backup.tgz | docker compose run --rm --no-deps -T seda tar -xzf - -C /data
docker compose up -d
```

No PowerShell, a restauração por pipe pode alterar bytes do arquivo. Prefira
executar esse procedimento em terminal Linux/WSL ou copiar o arquivo para o
contêiner com `docker compose cp` e extraí-lo lá dentro.

Antes de restaurar sobre dados existentes, faça um backup do estado atual.

## Operação e diagnóstico

Verificações rápidas:

```text
GET /health/live    processo responde
GET /health/ready   aplicação e dependências locais prontas
GET /system/status  diagnóstico detalhado; exige autenticação
```

Use `/health/live` para saber se o processo caiu e `/health/ready` para saber
se banco e uploads estão aptos a receber trabalho. O `ready` também informa se
Gemini e Tesseract estão disponíveis, mas a ausência de um deles não derruba a
prontidão porque há fallback/revisão manual. `/system/status` é o diagnóstico
detalhado para usuários autenticados, sem expor segredos.

Problemas comuns:

- **Porta 8000 ocupada:** encerre o processo antigo ou altere a porta do
  Uvicorn/Compose de forma consciente.
- **Erro de JWT ao iniciar:** defina `SEDA_JWT_SECRET` com pelo menos 32
  caracteres.
- **Gemini não extrai:** confira chave, modelo, tier, cota, internet e logs;
  documentos podem ter caído para `local_fallback`.
- **Fallback com campos vazios:** confirme Tesseract e idioma `por`; PDF
  digitalizado ruim pode exigir reenvio com melhor resolução.
- **Conflito ao salvar:** outra pessoa alterou o documento. Recarregue, compare
  e salve novamente a partir da versão atual.
- **Docker não sobe:** rode `docker compose ps` e `docker compose logs seda`;
  confira se `.env` existe e se o segredo JWT foi preenchido.

Não exponha a porta diretamente à internet sem uma revisão específica de HTTPS,
proxy reverso, autenticação, backup, limites e monitoramento. A configuração
padrão foi pensada para computador ou rede local controlada.

## Atualização

1. Faça backup de banco, uploads e `.env`.
2. Pare o processo ou rode `docker compose down`.
3. Atualize os arquivos do projeto sem sobrescrever `.env`, banco ou uploads.
4. Reinstale dependências locais ou reconstrua a imagem:

```bash
docker compose up -d --build
```

5. Verifique `/health/ready`, faça login e teste um documento sintético.
6. Consulte o [CHANGELOG](./CHANGELOG.md) para mudanças de comportamento.

Ao migrar de versão antiga, lembre que o padrão agora é Gemini e que a
interface usa somente a porta 8000.

## Avaliação de precisão

`backend/evaluate_extraction.py` mede a precisão com um conjunto JSONL
anonimizado, no motor clássico, no Gemini ou nos dois (`--engine both`).
Casos de texto usam os campos clássicos; casos de arquivo aceitam tipo
documental, colunas pedidas e tabela esperada. O relatório traz precisão
por campo e por tipo documental, campos ausentes/errados, precisão de
células e linhas exatas de tabela — só contagens e taxas, nunca valores.

```bash
python -m backend.evaluate_extraction dataset.jsonl --confirm-anonymized --engine both
```

Use documentos sintéticos ou anonimizados, principalmente no tier gratuito
do Gemini. É essa medição, com layouts representativos da operação, que
valida os schemas ainda provisórios de extrato, informe e nota de corretagem.

## Testes

Instale as dependências de desenvolvimento:

```bash
python -m pip install -r backend/requirements-dev.txt
```

No Windows, troque `python` por `.\.venv\Scripts\python.exe` se não tiver
ativado o ambiente virtual.

Execute:

```bash
python -m pip check
python -m ruff check backend
python -m unittest discover -s backend/tests -v
```

Verificação de sintaxe e smoke test do frontend (abre a tela de revisão
com DOM mínimo e API falsa, sem dependências; pega erros de execução que
o `node --check` não pega). No PowerShell:

```powershell
foreach ($file in (Get-ChildItem frontend\js\*.js)) {
    node --check $file.FullName
    if ($LASTEXITCODE -ne 0) { throw "Falha na sintaxe de $($file.Name)" }
}
node --test frontend\tests\review-smoke.test.mjs
```

Em Bash, use:

```bash
for file in frontend/js/*.js; do node --check "$file"; done
node --test frontend/tests/review-smoke.test.mjs
```

A CI executa essas verificações em Ubuntu e Windows com Python 3.12 e Node.js
22. O Tesseract em português é instalado no Ubuntu; no Windows, testes que
dependem do executável de OCR devem ser pulados quando ele não estiver
disponível.

## Limitações

- O S.E.D.A. é voltado a instalação local ou servidor interno de uma empresa,
  não a SaaS público multi-inquilino.
- SQLite e estado em memória de bloqueio/circuit breaker pressupõem um único
  processo. Não aumente workers/réplicas sem revisar persistência e concorrência.
- A extração ocorre no fluxo de envio/reextração; lotes grandes podem demorar e
  não há fila distribuída de processamento.
- A confiança retornada pelo Gemini não é probabilidade calibrada.
- Schemas de extrato, informe e nota de corretagem precisam ser validados com
  os layouts reais da operação.
- O fallback Tesseract/regras é substancialmente mais fraco que o Gemini em
  tabelas e colunas livres.
- Banco e uploads não são criptografados pela aplicação; proteja disco, volume,
  backups e permissões do sistema operacional.
- O token de sessão fica no navegador durante a aba; XSS continua sendo um
  risco a controlar.
- Não há coleta pública por link, caixa de e-mail de entrada, add-on de Google
  Sheets nem API pública para terceiros nesta versão.

## Estrutura do projeto

```text
.
├── backend/
│   ├── auth/                 autenticação e permissões
│   ├── extraction/           Gemini, leitura local e schemas
│   ├── routes/               endpoints da API
│   ├── backup.py             backup/verificação/restauração (CLI)
│   ├── evaluate_extraction.py avaliação de precisão clássico/Gemini
│   ├── retention.py          política de retenção opcional
│   ├── tests/                testes automatizados
│   ├── API.md                referência da API
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/                 interface servida pelo FastAPI
│   ├── js/core.js            estado, helpers e shell compartilhados
│   ├── js/screen-*.js        uma tela por arquivo
│   ├── js/app.js             roteamento e inicialização
│   └── tests/                smoke test do frontend (node --test)
├── .env.example              modelo de configuração
├── iniciar-seda.bat          iniciador Windows de processo único
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── CHANGELOG.md
└── README.md
```

A referência de endpoints, parâmetros e códigos de resposta está em
[backend/API.md](./backend/API.md).
