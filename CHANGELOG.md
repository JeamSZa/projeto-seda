# Changelog

## [1.0.0] - 2026-12-17

### Funcionalidades

- Fluxo de trabalho **Enviar → Extrair → Revisar → Exportar**, com frontend e
  API FastAPI servidos no mesmo processo e na mesma origem.
- Envio de PDF, JPG, PNG e WebP, individualmente ou em lote; suporte a PDFs
  protegidos por senha, fila com progresso e captura pela câmera do dispositivo.
- Formatos de extração para identificação automática, extrato bancário,
  nota/cupom, recibo, fatura e formatos personalizados da empresa. Administradores
  podem salvar modelos de colunas para reutilização.
- Extração principal pelo Gemini e leitura local com Tesseract como fallback.
  O modo gratuito exige confirmação de que o documento é sintético ou
  anonimizado; as extrações de reserva são identificadas para revisão reforçada.
- Revisão lado a lado com o documento original, visualização ampliada,
  navegação por páginas, localização de trechos de origem e confirmação de
  campos e linhas com baixa confiança.
- Controle de concorrência na revisão com `version` e `expected_version`, para
  evitar que alterações mais antigas sobrescrevam uma revisão recente.
- Organização de documentos por lote, paginação, filtros por texto, status,
  tipo, origem e modo de extração, além de exclusão múltipla.
- Exportação de documentos aprovados para Excel e, conforme o formato, CSV,
  JSON e Word (`.docx`).
- Autenticação com os papéis `super_admin`, `admin` e `user`, administração de
  equipe, troca obrigatória de senha temporária e trilha de auditoria.
- Notificações, histórico de documentos, configurações da conta e diagnóstico
  operacional autenticado.

### Operação e proteção de dados

- Instalação guiada no Windows por `instalar-e-iniciar.bat`, configuração
  inicial do ambiente e criação do primeiro Super Admin.
- Execução com Docker Compose, usuário de contêiner não-root, armazenamento
  persistente e publicação padrão somente em `127.0.0.1`.
- Endpoints de saúde `/health/live` e `/health/ready` e diagnóstico
  autenticado em `/system/status`.
- Backup, verificação de integridade e restauração pela CLI, com cópia
  consistente do SQLite e manifesto SHA-256. O arquivo `.env` fica fora do
  backup e deve ser guardado separadamente.
- Política opcional de retenção de documentos, desligada por padrão.
- Avaliação da precisão de extração com conjuntos JSONL anonimizados e
  relatórios de métricas sem exposição dos valores extraídos.
- Proteção contra arquivos inválidos e limites de tamanho e processamento;
  banco e uploads não são criptografados pela aplicação e exigem proteção no
  disco e nos backups.

### Interface, testes e correções

- JavaScript organizado em módulos compartilhados e uma tela por arquivo;
  configurações do VS Code para execução, testes e depuração.
- Testes automatizados do backend e smoke tests do frontend; CI em Windows e
  Ubuntu com verificação de dependências, Ruff e sintaxe JavaScript.
- Tratamento de timeouts e falhas transitórias do Gemini com retentativas,
  circuit breaker e fallback local, sem encerrar o envio com erro interno.
- Ajustes de visualização do documento, incluindo limite de resolução
  compatível com a API, opção de ocultar o original e divisão de tela que
  preserva a área da tabela.
- Estado do provedor configurado refletido corretamente no diagnóstico do
  sistema.
