# Política de Privacidade — JARVIS

_Última atualização: 30 de agosto de 2026_

O **JARVIS** é um assistente pessoal de código aberto, executado **localmente** no
computador do próprio usuário. Este documento explica quais dados o aplicativo
acessa e como eles são tratados.

## Quem opera o aplicativo

O JARVIS é um projeto **pessoal e individual**. Não há empresa, servidor central
nem operação comercial por trás dele: cada pessoa roda a sua própria cópia na sua
própria máquina.

## Quais dados o aplicativo acessa

Quando você conecta a sua conta Google, o JARVIS pode acessar, **somente sob o seu
comando e apenas durante o uso**, os seguintes dados através das APIs oficiais do
Google:

- **Gmail (leitura):** ler os assuntos/remetentes de emails recentes para te
  responder por voz quando você pergunta (ex.: "tenho email novo?").
- **Gmail (envio):** enviar um email que **você** ditou, após a sua confirmação.
- **Google Agenda (eventos):** ler os próximos compromissos e criar um evento que
  **você** pediu, após a sua confirmação.

O aplicativo **não** lê, coleta ou transmite esses dados para nenhum outro fim.

## Como os dados são usados e armazenados

- Os dados do Google são usados **exclusivamente** para executar a ação que você
  solicitou naquele momento (ler, resumir por voz, enviar ou agendar).
- **Nada é armazenado em servidores externos.** O processamento acontece na sua
  máquina. As credenciais de acesso (o `token.json` gerado pelo Google após a sua
  autorização) ficam **apenas no seu computador**.
- O JARVIS **nunca vê nem guarda a sua senha** — a autenticação é feita pelo
  próprio Google (OAuth), que devolve somente um token de acesso.
- **Nenhum dado é vendido, compartilhado ou usado para publicidade.**

## Uso Limitado (Google API Services User Data Policy)

O uso das informações recebidas das APIs do Google pelo JARVIS, e a transferência
dessas informações, obedecem à
[Política de Dados do Usuário dos Serviços de API do Google](https://developers.google.com/terms/api-services-user-data-policy),
incluindo os requisitos de **Uso Limitado** (_Limited Use_). Os dados do usuário
são usados unicamente para prover e melhorar as funções visíveis ao usuário
descritas acima, e não são transferidos a terceiros exceto quando necessário para
prover essas funções, exigido por lei ou com o consentimento do usuário.

## Revogar o acesso

Você pode revogar o acesso do JARVIS à sua conta Google a qualquer momento em
[myaccount.google.com/permissions](https://myaccount.google.com/permissions).
Basta também apagar o arquivo `token.json` da pasta do projeto.

## Contato

Dúvidas sobre esta política: **vinimenegotto2024@gmail.com**
