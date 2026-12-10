# S.E.D.A.

O **S.E.D.A.** é uma aplicação web local para organizar documentos financeiros,
extrair dados para revisão humana e exportar os resultados em formatos
tabulares.

O projeto combina uma interface estática, uma API Python e persistência SQLite.
Os documentos e o banco permanecem no computador que executa a aplicação,
exceto quando o operador opta por enviar arquivos ao Gemini.

> **A extração automática é assistiva, não uma validação contábil.** Revise e
> aprove os campos antes de usá-los ou exportá-los.

## Sumário

- [Recursos](#recursos)
- [Tecnologias e requisitos](#tecnologias-e-requisitos)
- [Instalação e configuração no Windows](#instalação-e-configuração-no-windows)
- [Iniciar e encerrar](#iniciar-e-encerrar)
- [Fluxo de uso](#fluxo-de-uso)
- [OCR com Tesseract](#ocr-com-tesseract)
- [Extração opcional com Gemini](#extração-opcional-com-gemini)
- [Exportação](#exportação)
- [Dados, transferência e backup](#dados-transferência-e-backup)
- [API](#api)
- [Testes e avaliação](#testes-e-avaliação)
- [Solução de problemas](#solução-de-problemas)
- [Segurança e limitações](#segurança-e-limitações)
- [Estrutura do repositório](#estrutura-do-repositório)

## Recursos

- Upload e gestão de arquivos PDF, JPG, PNG e WebP, limitados a **10 MB por
  arquivo**.
- Extração local de texto em PDFs e OCR opcional para imagens e PDFs digitalizados.
- Fluxo em três etapas: envio, conferência humana e exportação.
- Campos padrão para documentos genéricos, extratos bancários, informes de
  rendimentos e notas de corretagem. Os schemas específicos são provisórios.
- Extração opcional com Gemini para classificação de documentos, sugestão de
  colunas ou preenchimento de colunas definidas pelo usuário.
- Edição de campos e linhas, revisão de confiança, trechos de origem e
  visualização da página correspondente no documento original.
- Extração de uma ou várias linhas por documento e modelos reutilizáveis de
  colunas.
- Aprovação ou rejeição de documentos, notificações, histórico, relatórios,
  dashboard e administração de usuários.
- Exportação individual ou em lote, incluindo Excel; extrações por colunas
  também aceitam CSV, JSON e Word (`.docx`).
- Banco SQLite local e arquivos enviados em `backend/uploads/`.

## Tecnologias e requisitos

- Windows 10/11 de 64 bits para o iniciador incluído.
- Python **3.12 ou mais recente**.
- Google Chrome ou Mozilla Firefox atualizado.
- Internet para carregar Bootstrap, ícones e fontes da interface; Gemini também
  requer conexão externa.
- **Opcional:** Tesseract OCR para Windows com os dados do idioma português
  (`por`). PDFs com texto selecionável podem ser processados sem Tesseract.

O SQLite já acompanha o Python. Não é necessário instalar Node.js/npm, um
servidor SQLite separado ou ferramentas para compilar o frontend. As dependências
Python do backend são instaladas pelo `pip`.

## Instalação e configuração no Windows

Execute os comandos no PowerShell, na pasta raiz do repositório.

### 1. Criar o ambiente e instalar dependências

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Não é necessário ativar `.venv`: os comandos usam diretamente o Python do
ambiente virtual.

### 2. Criar a configuração local

Copie o modelo e gere um segredo JWT aleatório:

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Abra `.env` em um editor, copie o segredo gerado para `SEDA_JWT_SECRET` e salve:

```powershell
notepad .env
```

O segredo deve ter pelo menos 32 caracteres. O arquivo `.env` contém
configurações privadas e chaves: não o publique, não o envie em issues e não o
inclua em commits. Ele já está excluído pelo `.gitignore`.

### 3. Criar o primeiro usuário

```powershell
.\.venv\Scripts\python.exe -m backend.create_superadmin
```

Informe nome, e-mail e senha quando solicitado. O projeto não cria credenciais
de administrador padrão.

## Iniciar e encerrar

Use o [iniciador Windows](./iniciar-seda.bat), que abre a API e a interface em
terminais separados e inicia o navegador:

```powershell
.\iniciar-seda.bat
```

Entre com o Super Admin criado. Acesse também:

- Interface: <http://localhost:5500/index.html>
- Documentação interativa da API: <http://localhost:8000/docs>

Mantenha os dois terminais abertos durante o uso. Para encerrar, pressione
**Ctrl+C** em cada janela de serviço. Fechar apenas o navegador não encerra a
API nem o servidor da interface.

### Início manual

Se preferir não usar o iniciador, abra dois terminais na raiz do projeto.

Terminal 1 — API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — interface:

```powershell
.\.venv\Scripts\python.exe -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

Abra <http://localhost:5500/index.html>. Não abra os arquivos HTML diretamente
do sistema de arquivos: use o servidor local.

## Fluxo de uso

1. **Enviar:** escolha arquivos e o modo de extração. O modo padrão usa os
   campos do S.E.D.A.; colunas próprias e colunas sugeridas requerem Gemini.
2. **Revisar:** abra o documento, compare os campos com o original, corrija os
   valores e confirme os campos de baixa confiança.
3. **Exportar:** aprove os documentos e selecione-os para criar a exportação.

Na conferência, campos com confiança abaixo de `0.8` aparecem primeiro e devem
ser editados ou confirmados antes da aprovação pela interface. A confiança
fornecida pelo Gemini não é uma probabilidade calibrada.

Os campos não encontrados ficam vazios para preenchimento manual. A aplicação
não deve inventar valores para completar documentos.

### Tipos e layouts

Os tipos iniciais são `generico`, `extrato_bancario`, `informe_rendimentos` e
`nota_corretagem`. Os schemas específicos são provisórios e precisam ser
validados para cada operação. Sem classificação Gemini, o tipo inicial é
`generico`.

Nos modos de colunas, escolha uma linha por arquivo ou várias linhas por
documento. O modo de várias linhas é útil, por exemplo, para itens de notas ou
lançamentos de extrato. Na conferência, as linhas podem ser editadas. Um
cabeçalho também pode conter uma conta ou instrução entre parênteses, como
`Total (Quantidade × Preço unitário)`.

PDFs protegidos podem ser enviados com senha para processamento. A senha é usada
somente para abrir o arquivo e não é armazenada.

## OCR com Tesseract

Para fazer OCR de imagens e PDFs digitalizados no Windows:

1. Instale o Tesseract, por exemplo usando o instalador do
   [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki).
2. Inclua o idioma Portuguese (`por`) durante a instalação.
3. Reinicie a API. Na inicialização, o backend procura o executável no `PATH` e
   em locais comuns, incluindo
   `C:\Program Files\Tesseract-OCR\tesseract.exe`.

Se o Tesseract estiver em outro local, configure `TESSERACT_CMD` no `.env`:

```text
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

Sem Tesseract, PDFs que já contêm texto selecionável continuam processáveis;
imagens e PDFs digitalizados não terão OCR. Arquivos enviados anteriormente não
são processados novamente automaticamente: use a ação de reextração ou envie-os
novamente após corrigir a configuração.

## Extração opcional com Gemini

O S.E.D.A. funciona localmente sem Gemini. Para ativá-lo, configure no `.env`:

```text
SEDA_LLM_PROVIDER=gemini
GEMINI_API_KEY=sua_chave_local
```

Use uma chave criada no
[Google AI Studio](https://aistudio.google.com/docs/api-key). Não a compartilhe
nem a versione. Reinicie a API depois de alterar o `.env`, pois a configuração
é carregada na inicialização.

`SEDA_LLM_DATA_TIER` declara o tier (`free` ou `paid`); a aplicação não consegue
verificar o faturamento ou a cota da conta. O modelo padrão é
`gemini-3.5-flash-lite`, mas o acesso depende da disponibilidade para a conta,
região e cota.

### Privacidade do Gemini

No tier gratuito, o frontend exige confirmação explícita antes de enviar o
arquivo ao Gemini. Autorize o envio **somente** para arquivos sintéticos ou
devidamente anonimizados. O S.E.D.A. não detecta nem valida anonimização.
Segundo os termos do serviço, dados enviados ao tier gratuito podem ser usados
para melhorar produtos e analisados por revisores humanos. Consulte os
[termos da Gemini API](https://ai.google.dev/gemini-api/docs/terms) e avalie
requisitos legais e de privacidade antes de habilitar o serviço, inclusive no
tier pago.

Sem confirmação no tier gratuito, a extração padrão permanece local. Os modos
de colunas personalizadas e sugeridas não enviam nem persistem o arquivo sem a
confirmação. Uma falha de Gemini nesses modos deixa o documento disponível para
nova tentativa; a ação **Extrair localmente** reprocessa com os campos padrão,
sem enviar o conteúdo ao Gemini.

### Variáveis do Gemini

| Variável | Padrão | Descrição |
|---|---|---|
| `SEDA_LLM_PROVIDER` | `classic` | Provedor: `classic` ou `gemini`. |
| `GEMINI_API_KEY` | vazio | Chave da Gemini API; mantenha privada. |
| `SEDA_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo solicitado. |
| `SEDA_LLM_DATA_TIER` | `free` | Tier declarado: `free` ou `paid`. |
| `SEDA_GEMINI_TIMEOUT_SECONDS` | `30` | Timeout por tentativa, de 1 a 300 segundos. |
| `SEDA_GEMINI_MAX_RETRIES` | `3` | Retentativas após a chamada inicial. |
| `SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS` | `90` | Orçamento total por requisição. |
| `SEDA_GEMINI_BREAKER_FAILURES` | `3` | Falhas para abrir o circuit breaker. |
| `SEDA_GEMINI_BREAKER_WINDOW_SECONDS` | `60` | Janela para contabilizar falhas. |
| `SEDA_GEMINI_BREAKER_COOLDOWN_SECONDS` | `60` | Duração da pausa após abrir o breaker. |
| `SEDA_GEMINI_FALLBACK_MODEL` | vazio | Modelo alternativo opcional após falha transitória. |

O modo padrão pode usar fallback local após falhas transitórias do Gemini. Erros
de configuração e respostas inválidas não fazem fallback. Nos modos
personalizado/automático não há substituição silenciosa: revise ou reextraia o
documento.

## Exportação

- **Excel (`.xlsx`):** formato padrão, disponível para documentos aprovados.
  Schemas padrão que possuem tabelas podem gerar abas relacionadas.
- **CSV e JSON:** disponíveis para extrações por colunas definidas ou sugeridas.
- **Word (`.docx`):** exporta as extrações por colunas como tabela.
- **Exportação em lote:** reúne os documentos selecionados em uma tabela e
  inclui a coluna `Arquivo` para identificar a origem. Colunas diferentes são
  alinhadas; valores ausentes ficam vazios.
- **Padronização:** `normalize=true` converte conservadoramente datas e valores
  monetários reconhecidos para formatos nativos. Disponível para extrações por
  colunas.

As exportações são geradas em memória e não ficam acumuladas na pasta de
uploads.

## Dados, transferência e backup

Os dados locais ficam em:

- `backend/app.db`: usuários, metadados, modelos, histórico e registros.
- `backend/uploads/`: arquivos enviados.
- `.env`: segredo JWT e configurações locais.

Para migrar uma instalação, copie o banco, a pasta de uploads e o `.env` por um
meio privado. Preserve o mesmo `SEDA_JWT_SECRET` para manter tokens existentes;
se ele mudar, os usuários precisarão entrar novamente. Mantenha banco e uploads
juntos para que os registros continuem apontando para os arquivos corretos.
Os caminhos dos novos uploads são relativos à pasta configurada de uploads, por
isso renomear ou mover a pasta do projeto não exige ajustes no banco. Registros
criados por versões anteriores também são localizados na pasta atual de uploads
quando o caminho absoluto antigo não existe.

Não copie `.venv` para outro computador. Recrie o ambiente e instale as
dependências conforme as instruções acima. Em uma instalação limpa, o banco é
criado automaticamente e não é necessário copiar os uploads.

O banco e os uploads estão excluídos do Git. Faça cópias de segurança em local
seguro se precisar preservar esses dados.
Antes de enviar um commit, confira com `git status` se ele contém apenas
arquivos do projeto; não force a inclusão de configurações privadas ou dados
locais.

## API

A API local usa `http://localhost:8000`; o Swagger está em
<http://localhost:8000/docs>. Os endpoints exigem autenticação quando aplicável
e as permissões são verificadas no backend.

Principais grupos de rotas:

- `/auth`: login, sessão e alteração de senha.
- `/documents`: upload, consulta, revisão, reextração, exclusão e visualização.
- `/document-types`: schemas documentais disponíveis.
- `/export`: exportação individual e em lote.
- `/templates`: modelos de colunas.
- `/notifications`: notificações e histórico.
- `/dashboard/summary`: métricas do dashboard.
- `/users` e `/audit-log`: administração restrita por perfil.

Consulte a [referência completa da API](./backend/API.md) para parâmetros,
formatos de resposta e exemplos de integração.

## Testes e avaliação

Instale as dependências de desenvolvimento e execute a suíte:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
```

Para avaliar a extração clássica, crie um arquivo JSONL com campos `text` e
`expected`, usando apenas exemplos sintéticos ou devidamente anonimizados:

```json
{"text":"Nome: CLIENTE TESTE\nValor total: R$ 1.234,56","expected":{"cliente":"CLIENTE TESTE","valor_total":"1234.56"}}
```

Execute a avaliação local com confirmação explícita:

```powershell
.\.venv\Scripts\python.exe -m backend.evaluate_extraction --confirm-anonymized caminho\para\avaliacao.jsonl
```

O avaliador não chama provedores de IA e imprime métricas agregadas, sem incluir
os valores do conjunto no relatório.

## Solução de problemas

- **O iniciador informa que `.venv` não foi encontrado:** execute a criação do
  ambiente e a instalação das dependências descritas acima.
- **O iniciador informa que `.env` não foi encontrado:** copie
  `.env.example` para `.env`, configure `SEDA_JWT_SECRET` e crie o Super Admin.
- **A página não conecta à API:** confirme que os terminais da API e da
  interface continuam abertos. Se uma porta já estiver em uso, encerre o
  processo que a utiliza antes de iniciar o S.E.D.A. novamente.
- **A extração com Gemini falha:** verifique `SEDA_LLM_PROVIDER`, a chave, o
  acesso ao modelo, a cota e a confirmação de privacidade exigida no tier
  gratuito; reinicie a API após alterar `.env`.
- **OCR não encontra texto em imagem ou PDF digitalizado:** confirme que o
  Tesseract e o idioma `por` estão instalados e que a API foi reiniciada após a
  configuração.
- **Estilos, ícones ou fontes não carregam:** a interface busca esses recursos
  por CDN; confirme o acesso à internet.

## Segurança e limitações

- O sistema foi documentado para execução local; não o exponha diretamente à
  internet sem revisar autenticação, HTTPS, CORS, armazenamento e infraestrutura.
- `SEDA_JWT_SECRET` é obrigatório e deve ter pelo menos 32 caracteres.
- O token de sessão fica em `sessionStorage`; isso reduz a persistência em
  relação a `localStorage`, mas não protege contra XSS.
- Bloqueio de login e circuit breaker são mantidos em memória e não coordenam
  múltiplos processos.
- OCR e extração podem falhar ou produzir dados incompletos. Sempre confira os
  documentos e os resultados.
- Os schemas documentais específicos são provisórios.
- Bootstrap, Bootstrap Icons e fontes são carregados por CDN, exigindo internet
  para a apresentação completa da interface.
- O projeto não inclui coleta por terceiros, caixa de e-mail, integração com
  Google Sheets, gestão comercial de planos/cotas ou conversão para Word que
  preserve o layout original.

## Estrutura do repositório

```text
.
├── .env.example
├── iniciar-seda.bat
├── .vscode/
├── backend/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── file_validation.py
│   ├── models.py
│   ├── notifications.py
│   ├── routes/
│   ├── auth/
│   ├── extraction/
│   ├── tests/
│   ├── API.md
│   ├── requirements.txt
│   └── requirements-dev.txt
└── frontend/
    ├── index.html
    ├── dashboard.html
    ├── documentos.html
    ├── conferencia.html
    ├── exportacao.html
    ├── notificacoes.html
    ├── historico.html
    ├── relatorios.html
    ├── configuracoes.html
    ├── css/
    └── js/
```
