# Gmail SMTP setup

The SMTP configuration is global to this installation. Have the server administrator set these values in the application's existing server environment file, without replacing any other settings:

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USERNAME=sutradharpm.vamansh@gmail.com
SMTP_FROM=sutradharpm.vamansh@gmail.com
SMTP_PASSWORD=<enter-the-Google-app-password-privately>
```

Create the Google app password in the Google Account's security settings if the account supports it. The account owner should enter the app password directly on the server; do not add it to source control or send it in chat. Restart the application service after updating the server environment, then use System Settings > Mail Service > Send test email. The administrator's application account needs an email address to receive the test.

The server must be able to reach smtp.gmail.com on port 587. Password reset, one-time sign-in codes, and eligible backup notifications use this service. Existing Gmail account settings and application data are not modified by this setup.
