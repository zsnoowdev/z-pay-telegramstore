# Prompt para instalar o ZPay-Telegram-Store em uma VPS

Copie o bloco abaixo e envie para sua IA. Preencha os campos entre colchetes com os dados que você já tiver. Insira os tokens e segredos diretamente no `.env` da VPS.

```text
Atue como engenheiro DevOps. Quero instalar e validar o ZPay-Telegram-Store
na minha VPS usando minhas próprias contas do Telegram e da Z.PAY.

Repositório
https://github.com/zsnoowdev/z-pay-telegramstore

Meu ambiente
- VPS: [IP ou hostname]
- Usuário SSH com sudo: [usuário]
- Sistema: [Ubuntu 22.04 ou informe a versão]
- Domínio para o webhook: [ex. loja.meudominio.com]
- DNS já aponta para a VPS? [sim/não/não sei]
- Método de deploy: [systemd + nginx, padrão / Docker Compose + nginx]
- Bot de teste criado no BotFather? [sim/não]
- Conta Z.PAY com chaves de API disponíveis? [sim/não]
- Catálogo: [usar os dois exemplos / configurar meus produtos e URLs HTTPS]

Objetivo
Deixar o bot e o FastAPI rodando em uma única instância por token. Quero
conseguir abrir o bot no Telegram, usar /start, escolher um produto,
receber o QR Code e o Pix copia e cola no sandbox e receber o link
automaticamente após simular a aprovação. Uma cobrança pendente ou
expirada deve ficar sem acesso ao produto.

Como trabalhar
1. Leia o README.md, o .env.example e a configuração do método de deploy
   escolhido. Use a versão atual do repositório como referência. Se tiver
   acesso autorizado ao servidor, faça o deploy e valide cada etapa.
   Descubra a versão do sistema, as ferramentas instaladas e as portas
   disponíveis pela sessão que eu já tiver disponibilizado. Use Ubuntu
   com systemd + nginx como caminho padrão quando o ambiente permitir.
   Agrupe em uma mensagem apenas o que faltar para o próximo passo,
   como o acesso à VPS ou o domínio que posso usar. Aproveite as respostas
   já dadas e prossiga com as tarefas que não dependem delas. Sem acesso
   SSH, passe os comandos em ordem e indique em qual máquina rodar cada um.
2. Confira a versão do Ubuntu, se o domínio aponta para a VPS e se as
   portas 80, 443 e a porta local escolhida estão disponíveis. Preserve
   os serviços e sites já existentes. Se houver uma instalação da loja,
   verifique o estado do serviço e faça backup consistente do SQLite
   antes de atualizar.
3. Oriente a criação de um bot de teste pelo comando /newbot do BotFather
   e a geração do client-id e client-secret no Dashboard da Z.PAY, se eu
   ainda precisar dessas etapas. Use ZPAY_MODE=sandbox. Peça que eu
   insira TELEGRAM_BOT_TOKEN, ZPAY_CLIENT_ID, ZPAY_CLIENT_SECRET e
   ZPAY_WEBHOOK_SECRET diretamente no .env da VPS. Mantenha os valores
   fora do chat, do histórico de comandos, do Git e dos logs.
4. Obtenha ou me oriente a obter o segredo de teste com a rota autenticada
   GET /api/v1/sandbox/webhook-secret. Configure
   ZPAY_SANDBOX_WEBHOOK_URL=https://MEU_DOMINIO/webhook/zpay. O sandbox envia
   os eventos para essa URL, informada ao criar o Pix. Use o segredo de
   sandbox para validar esses eventos. Use o domínio HTTPS da VPS para
   esse teste. Se estiver fazendo o teste em localhost, siga o passo
   com ngrok do README.
5. Com systemd, instale Python 3.11, crie um ambiente virtual e instale
   requirements.txt. Configure o serviço com um usuário dedicado, a
   aplicação em /opt/zpay-store e o SQLite persistente em
   /var/lib/zpay-store/orders-sandbox.sqlite3, conforme o README.
   Com Docker Compose, use o Dockerfile e o docker-compose.yml do projeto,
   com o SQLite no volume persistente e a porta publicada em 127.0.0.1.
   Execute somente um dos métodos. Mantenha acesso restrito ao .env.
6. Configure o nginx e o certificado HTTPS para o domínio. Encaminhe
   /webhook/zpay para o Uvicorn, que deve ficar acessível apenas localmente
   no host. Valide a configuração do nginx antes de recarregá-lo. Confira
   que o serviço está ativo e que GET /healthz responde localmente.
7. Oriente como usar o bot depois de iniciar o serviço. O Python já
   registra /start para abrir o catálogo, /pedido para listar os próprios
   pedidos e /pedido ID_DO_PEDIDO para consultar um pedido específico.
   Se eu quiser mostrar os atalhos no menu, me guie no /setcommands do
   BotFather e passe estas linhas prontas para colar:
   start - Ver catálogo de produtos
   pedido - Consultar meus pedidos
   Revise app/products.json. Use os itens de exemplo para homologação e
   só peça os dados de catálogo se eu quiser cadastrar meus produtos.
   Para cada item novo, peça nome, descrição, preço e link HTTPS do
   arquivo. Gere um ID único e converta o preço em centavos.
8. Teste o fluxo do comprador na conversa privada com o bot. Envie /start,
   escolha um produto e confirme que aparecem o QR Code, o Pix copia e
   cola, o paymentId e o botão Verificar status. Verifique que /pedido
   encontra a compra pendente e que o link continua bloqueado.
   Use o paymentId com prefixo sbx_ na rota autenticada
   POST /api/v1/sandbox/payments/{paymentId}/simulate com {"status":"paid"}.
   Confira HTTP 204 no webhook e o botão Baixar produto recebido
   automaticamente na conversa do comprador.
   Em outro pedido, simule {"status":"expired"} e confira que o link
   continua bloqueado. Peça que eu execute as ações no Telegram ou no
   painel quando elas dependerem da minha conta.
9. Mantenha a validação HMAC, a checagem da titularidade do pedido e a
   condição de entrega em status paid. Se a implantação tiver como
   objetivo venda comercial de produtos digitais dentro do Telegram,
   explique a exigência de Telegram Stars. Faça a homologação em sandbox
   e preserve esse modo ao concluir.
10. Ao terminar, informe a URL do webhook, o método de deploy, o caminho
    do código e do banco, como ver os logs e como reiniciar o serviço.
    Liste os testes que você realizou, o resultado observado e qualquer
    etapa que ainda dependa de mim. Use exemplos com dados fictícios
    sempre que precisar mostrar como uma credencial é configurada.
```
