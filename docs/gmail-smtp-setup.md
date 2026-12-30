# Gmail SMTP setup

Sign in as Super Admin and open **System Settings → Mail Service** over HTTPS. Select **Use Gmail settings**, then enter:

- SMTP server: `smtp.gmail.com`
- Port: `587`
- Security: `STARTTLS`
- Username and sender: `sutradharpm.vamansh@gmail.com`
- App password: enter the Google app password privately in the password field.

Save the settings, enter a test recipient, and select **Send test email**. Do not send the app password in chat or commit it to source control. Google may require two-step verification before an app password can be created.

The server must be able to reach `smtp.gmail.com` on port 587. Mail settings apply to the entire installation and are stored in a server-private file under the evidence directory; the password is not returned to the browser. Server environment SMTP settings remain the fallback until settings are saved on this page. Password reset, one-time sign-in codes and eligible backup notifications use this service.
