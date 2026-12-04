# Prompt para instalar o ZPay-Telegram-Store em uma VPS

Copie o bloco abaixo e envie para sua IA. Preencha os campos entre colchetes com os dados que você já tiver. Insira os tokens e segredos diretamente no `.env` da VPS.

```text
Atue como engenheiro DevOps. Quero instalar e validar o ZPay-Telegram-Store
na minha VPS usando minhas próprias contas do Telegram e da Z.PAY.

Repositório
https://github.com/williamsimass/ZPay-Telegram-Store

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
   Sem acesso SSH, entregue os comandos em ordem e diga em qual máquina
   rodar cada um. Peça só os dados que faltarem para avançar.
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
7. Revise app/products.json. Use os exemplos na homologação ou cadastre
   meus produtos e links HTTPS autorizados. Informe os preços em centavos
   e me avise se eu ainda precisar fornecer os links de download.
8. Teste /start no bot que eu criei. Gere um pedido e confirme que o Pix
   e o paymentId aparecem no chat e que o link continua bloqueado.
   Use o paymentId com prefixo sbx_ na rota autenticada
   POST /api/v1/sandbox/payments/{paymentId}/simulate com {"status":"paid"}.
   Confira HTTP 204 no webhook e o link recebido na conversa do comprador.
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
