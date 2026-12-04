# ZPay-Telegram-Store

```text
ZPay-Telegram-Store/
├── README.md
├── PromptIA.MD
├── LICENSE
├── .env.example
├── .gitignore
├── requirements.txt
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── database.py
│   ├── zpay_client.py
│   ├── webhook.py
│   ├── bot.py
│   └── products.json
├── database/
│   └── .gitkeep
├── tests/
│   └── test_store.py
├── run.py
├── Dockerfile
├── .dockerignore
└── docker-compose.yml
```

Bot em Python 3.11 para demonstrar um catálogo de produtos digitais, gerar cobranças Pix com a Z.PAY e enviar o link de download após a confirmação. O Telegram recebe atualizações por long polling. O FastAPI recebe webhooks da Z.PAY e o SQLite mantém os pedidos e as entregas em disco.

**Uso no Telegram.** Este projeto implementa a integração Pix e roda em sandbox por padrão. Para publicar vendas de produtos digitais dentro do Telegram, a plataforma exige [Telegram Stars](https://core.telegram.org/bots/payments-stars). O deploy da infraestrutura abaixo serve para homologar a integração Pix. O modo `live` descreve a conexão com o provedor para casos em que o Pix seja permitido.

## 1. Pré-requisitos

- Python 3.11, Git e acesso à internet para desenvolvimento local.
- Uma conta no Telegram, um bot de teste e uma conta ativa na Z.PAY com acesso à API.
- Ngrok para receber webhooks no computador local.
- Para a VPS, Ubuntu 22.04, acesso SSH com `sudo` e um domínio apontado para o servidor. O nginx termina o HTTPS.

## 2. Crie o bot no BotFather

1. No Telegram, abra o bot oficial [@BotFather](https://t.me/BotFather) e envie `/newbot`.
2. Envie o nome que o cliente verá, por exemplo, `Loja Pix Teste`.
3. Escolha um nome de usuário único terminado em `bot`, como `minha_loja_pix_teste_bot`.
4. Copie o token para `TELEGRAM_BOT_TOKEN` no seu `.env`.
5. Abra a conversa privada com seu bot pelo link enviado pelo BotFather. Depois de iniciar o serviço, envie `/start`.

Use tokens diferentes para homologação e uso real. Se um token vazar, revogue-o no BotFather e atualize o `.env`. Consulte o [guia do BotFather](https://core.telegram.org/bots/features#botfather).

## 3. Crie sua conta e as chaves da Z.PAY

1. Abra o [site da Z.PAY](https://zpaysolution.com/), crie uma conta e acesse o Dashboard.
2. Conclua as verificações solicitadas pelo painel para liberar o acesso à API.
3. No Dashboard, entre em **API** e gere o par `client-id` e `client-secret`.
4. Guarde os valores no `.env` como `ZPAY_CLIENT_ID` e `ZPAY_CLIENT_SECRET`. O segredo da API é exibido na geração das credenciais.
5. Obtenha também o **segredo de assinatura de webhook**. No sandbox, use `GET /api/v1/sandbox/webhook-secret` autenticado, conforme a etapa 6. No modo real, o segredo é exibido no cadastro da URL em **Dashboard → Webhooks**.

Consulte a [documentação da Z.PAY](https://zpaysolution.com/docs/) e o [SDK Python](https://github.com/Felix404snow/zpay-sdk-python).

## 4. Configure o projeto e instale as dependências

Clone o projeto público. Se estiver com os arquivos em mãos, abra a pasta do projeto e comece pelo comando `cp`.

```bash
git clone https://github.com/zsnoowdev/z-pay-telegramstore.git
cd z-pay-telegramstore
cp .env.example .env
chmod 600 .env
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

No PowerShell, use `Copy-Item .env.example .env`, `py -3.11 -m venv .venv` e `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. Nos passos seguintes, use `.\.venv\Scripts\python.exe run.py` para iniciar o serviço.

| Variável | Valor |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token gerado pelo BotFather. |
| `ZPAY_CLIENT_ID` | Identificador de API da Z.PAY. |
| `ZPAY_CLIENT_SECRET` | Segredo de API da Z.PAY. |
| `ZPAY_WEBHOOK_SECRET` | Segredo HMAC fornecido pela Z.PAY para o ambiente escolhido. |
| `ZPAY_MODE` | `sandbox` por padrão. `live` usa a API real e pode gerar cobranças reais. |
| `ZPAY_SANDBOX_WEBHOOK_URL` | URL HTTPS completa, incluindo `/webhook/zpay`. Obrigatória no sandbox. |
| `DATABASE_PATH` | Caminho opcional. Por padrão, `database/orders-sandbox.sqlite3` ou `database/orders-live.sqlite3`. |
| `HOST`, `PORT` | Endereço e porta do Uvicorn. Padrão `127.0.0.1:8000`. |

### Como cadastrar seus produtos

Hospede cada arquivo que você quer entregar e obtenha um link HTTPS. Abra [`app/products.json`](app/products.json), que já vem com um pack de figurinhas e um curso de exemplo. Edite esses itens ou adicione novos à lista.

| Campo | Como preencher |
| --- | --- |
| `id` | Identificador único com letras minúsculas, números ou hífens, como `curso-python`. |
| `name` | Nome do produto que aparece no catálogo e no botão. |
| `description` | Descrição curta que aparece junto do preço. |
| `price_cents` | Preço em centavos. Por exemplo, `4990` equivale a R$ 49,90. |
| `download_url` | Link HTTPS do arquivo que o comprador recebe depois da confirmação. Substitua os endereços de exemplo em `example.com`. |

Depois de salvar o catálogo, reinicie o serviço e envie `/start` para conferir os itens publicados. Cada pedido guarda o nome, o preço e o link da hora da compra. O acesso ao arquivo após a entrega depende das permissões configuradas na hospedagem.

## 5. Rode o bot e o Uvicorn

Para o primeiro teste em sandbox, configure a URL e o segredo conforme a etapa 6 antes de iniciar o serviço.

```bash
python run.py
```

O Uvicorn e o polling do Telegram rodam em paralelo no mesmo processo. Uma forma equivalente de iniciar o serviço é `uvicorn app.webhook:create_app --factory --host 127.0.0.1 --port 8000 --workers 1`. Execute apenas uma instância por token. Use `python run.py` para respeitar `HOST` e `PORT` do `.env`.

```bash
curl --fail http://127.0.0.1:8000/healthz
```

### Comandos do bot no Telegram

O código em [`app/bot.py`](app/bot.py) já associa os comandos às ações da loja. Depois que o serviço estiver rodando, experimente estes comandos na conversa privada com seu bot.

| Comando | O que faz |
| --- | --- |
| `/start` | Mostra os produtos, os preços e um botão por item. |
| `/pedido` | Lista os pedidos recentes da conta que enviou o comando. |
| `/pedido ID_DO_PEDIDO` | Consulta um pedido específico da própria conta. Use o ID mostrado pelo bot. |

Para exibir os atalhos no menu do Telegram, envie `/setcommands` ao BotFather, selecione seu bot e cole estas duas linhas. Esse passo é opcional. Os comandos digitados no chat funcionam assim que o serviço está ativo. Confira o [guia do BotFather](https://core.telegram.org/bots/features#edit-bots).

```text
start - Ver catálogo de produtos
pedido - Consultar meus pedidos
```

### Como funciona uma compra

1. O cliente abre a conversa privada com o bot, envia `/start` e toca no produto escolhido.
2. O bot cria o pedido e a cobrança na Z.PAY. Em seguida, envia o QR Code, o Pix copia e cola e o botão **Verificar status**.
3. Enquanto o pedido estiver pendente, o cliente pode consultar o andamento pelo botão ou por `/pedido`. No sandbox, o lojista simula o pagamento pelo procedimento da próxima seção.
4. Quando a Z.PAY confirma o Pix, o bot envia o botão **Baixar produto** automaticamente na conversa do comprador. Se o pedido expirar, o cliente pode voltar ao catálogo e gerar outro pelo `/start`.

Esse é o fluxo de demonstração Pix. Para vender produtos digitais dentro do Telegram, a plataforma exige [Telegram Stars](https://core.telegram.org/bots/payments-stars).

## 6. Teste o webhook com ngrok e o sandbox da Z.PAY

1. Instale o [ngrok](https://ngrok.com/docs/gateway/endpoints/agent-cli-quickstart) e, em um terminal, inicie o túnel.

   ```bash
   ngrok config add-authtoken SEU_AUTHTOKEN
   ngrok http 8000
   ```

2. Copie a URL HTTPS do túnel e salve-a com a rota completa, por exemplo `ZPAY_SANDBOX_WEBHOOK_URL=https://seu-dominio.ngrok-free.app/webhook/zpay`. Atualize o `.env` e reinicie o serviço se a URL mudar. O sandbox usa essa URL ao criar cada cobrança.
3. Em Bash, na pasta do projeto, carregue o `.env` que você editou e faça a consulta abaixo. Salve o segredo retornado em `ZPAY_WEBHOOK_SECRET` e inicie `python run.py`. Em PowerShell, use `curl.exe` com as credenciais em `$env:ZPAY_CLIENT_ID` e `$env:ZPAY_CLIENT_SECRET`.

   ```bash
   set -a
   . ./.env
   set +a
   curl --fail-with-body https://zpaysolution.com/api/v1/sandbox/webhook-secret \
     -H "client-id: $ZPAY_CLIENT_ID" \
     -H "client-secret: $ZPAY_CLIENT_SECRET"
   ```

4. Envie `/start`, selecione um item e copie o `paymentId` com prefixo `sbx_` exibido no chat de teste. Confirme que o pedido ainda está pendente e que nenhum link de download apareceu.
5. Simule a confirmação no terminal em que você carregou as credenciais. Substitua `sbx_ID_DO_PAGAMENTO` pelo ID copiado.

   ```bash
   curl --fail-with-body -X POST \
     'https://zpaysolution.com/api/v1/sandbox/payments/sbx_ID_DO_PAGAMENTO/simulate' \
     -H "client-id: $ZPAY_CLIENT_ID" \
     -H "client-secret: $ZPAY_CLIENT_SECRET" \
     -H 'Content-Type: application/json' \
     -d '{"status":"paid"}'
   ```

6. Confira no inspetor do ngrok que `POST /webhook/zpay` recebeu HTTP 204. O Telegram deve receber o link automaticamente. Para testar uma expiração, use outro pedido pendente e envie `{"status":"expired"}`. Nesse caso, o produto fica bloqueado.

No modo `live`, cadastre `https://seu-dominio/webhook/zpay` em **Dashboard → Webhooks**, habilite `payment.created`, `payment.paid`, `payment.expired` e `payment.failed` e use o segredo daquela URL. O sandbox usa seus próprios eventos, com prefixo `sandbox.`. Use a [referência de webhooks da Z.PAY](https://zpaysolution.com/docs/#webhooks).

## 7. Deploy no Ubuntu 22.04 com systemd e nginx

Se você quiser ajuda de uma IA para instalar o projeto na sua VPS, copie o prompt do [PromptIA.MD](PromptIA.MD).

### Serviço da aplicação

Instale Git, nginx e Certbot. Disponibilize Python 3.11 antes de criar o serviço. Se ele ainda não estiver instalado, siga a [instalação do uv](https://docs.astral.sh/uv/getting-started/installation/) como seu usuário de implantação e use os comandos abaixo para instalar o Python.

```bash
sudo apt update
sudo apt install -y git curl ca-certificates nginx certbot python3-certbot-nginx sqlite3
sudo useradd --system --user-group --home-dir /opt/zpay-store --shell /usr/sbin/nologin zpay-store
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0755 /opt/zpay-store
git clone https://github.com/zsnoowdev/z-pay-telegramstore.git /opt/zpay-store
cd /opt/zpay-store
```

Se você tem `python3.11` no sistema, execute `python3.11 -m venv .venv`. Se usa uv, os comandos abaixo instalam o Python em um caminho legível pelo serviço e usam esse interpretador no ambiente virtual.

```bash
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0755 /opt/zpay-python
UV_PYTHON_INSTALL_DIR=/opt/zpay-python uv python install 3.11
UV_PYTHON_INSTALL_DIR=/opt/zpay-python uv venv --seed --python 3.11 .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
sudo install -o root -g zpay-store -m 0640 .env.example .env
sudoedit /opt/zpay-store/.env
```

No `.env` da VPS, use `HOST=127.0.0.1`, `PORT=8000` e um caminho de banco em `/var/lib/zpay-store/`, por exemplo `DATABASE_PATH=/var/lib/zpay-store/orders-sandbox.sqlite3`. Para homologação na VPS, use seu domínio HTTPS em `ZPAY_SANDBOX_WEBHOOK_URL`. O systemd cria a pasta persistente pelo parâmetro `StateDirectory`.

Salve o serviço abaixo em `/etc/systemd/system/zpay-store.service`.

```ini
[Unit]
Description=ZPay Telegram Store
Wants=network-online.target
After=network-online.target

[Service]
User=zpay-store
Group=zpay-store
WorkingDirectory=/opt/zpay-store
ExecStart=/opt/zpay-store/.venv/bin/python /opt/zpay-store/run.py
Restart=on-failure
RestartSec=5
StateDirectory=zpay-store
StateDirectoryMode=0700
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now zpay-store
sudo journalctl -u zpay-store -f
```

### nginx e HTTPS

Aponte o DNS para a VPS e permita tráfego de entrada nas portas 80 e 443. Salve o bloco abaixo em `/etc/nginx/sites-available/zpay-store` e troque `loja.seudominio.com` pelo domínio configurado.

```nginx
server {
    listen 80;
    server_name loja.seudominio.com;
    client_max_body_size 64k;

    location = /webhook/zpay {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 9s;
    }

    location / {
        return 404;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/zpay-store /etc/nginx/sites-enabled/zpay-store
sudo nginx -t
sudo systemctl reload nginx
sudo certbot --nginx -d loja.seudominio.com
sudo certbot renew --dry-run
```

Verifique `/healthz` localmente na VPS e repita a compra simulada usando o domínio HTTPS. Ao atualizar o código ou o catálogo, instale as dependências no ambiente virtual e execute `sudo systemctl restart zpay-store`.

### Operação e recuperação

- O webhook confere o HMAC-SHA256 de `timestamp + "." + corpo bruto` com `X-ZPAY-Signature` e aceita uma diferença de até cinco minutos em `X-ZPAY-Timestamp`. Mantenha o relógio da VPS sincronizado.
- A aplicação salva uma referência única antes de criar a cobrança. Após um timeout, a reconciliação consulta a Z.PAY pela mesma referência, sem repetir a criação. Se a Z.PAY ainda responder que a referência é inexistente após dez minutos, o pedido é encerrado e o cliente pode iniciar outro pelo catálogo. No painel da Z.PAY, procure a descrição `Loja Telegram <ID do pedido>` para localizar a cobrança.
- A reconciliação também consulta cobranças pendentes com `paymentId` conhecido para cobrir webhooks perdidos. A entrega automática é persistida no SQLite e retomada após reinícios. Se o Telegram aceitar a mensagem e a confirmação se perder, o comprador pode receber o mesmo link novamente.
- Faça backup com a API de backup do SQLite, por exemplo `sudo sqlite3 /var/lib/zpay-store/orders-sandbox.sqlite3 ".backup '/caminho/seguro/zpay-backup.sqlite3'"`. Com Docker, preserve o volume `store-data` e use a mesma API de backup para obter uma cópia consistente com o serviço rodando. Mantenha o banco em disco local.

## 8. Docker Compose

Com Docker Engine e o plugin Compose instalados, preencha o mesmo `.env` e execute na pasta do projeto.

```bash
docker compose up --build -d
docker compose logs -f store
curl --fail http://127.0.0.1:8000/healthz
```

O serviço sobe em um contêiner sem acesso de root, com o catálogo montado em modo leitura e o SQLite em um volume persistente. A porta do host fica restrita a `127.0.0.1`. Para trocar de porta, edite `PORT` no `.env` e recrie o serviço. O Compose define o caminho do banco dentro do volume conforme `ZPAY_MODE`. Para servir a rota na VPS, use o mesmo nginx e HTTPS da etapa anterior. Escolha entre rodar o serviço pelo systemd ou pelo Docker Compose.

## 9. Testes, contribuições e licença

Com as dependências instaladas, execute `python -m unittest discover -s tests -v`. Os testes usam SQLite temporário, segredos de teste e respostas simuladas dos provedores.

Para contribuir, faça um fork, crie uma branch, rode os testes e abra um pull request. Descreva a mudança e como verificá-la. Ao alterar a integração, use o sandbox para verificar criação do Pix, confirmação assinada, expiração e entrega.

Código distribuído sob a [licença MIT](LICENSE). Os links de catálogo são exemplos de configuração.
