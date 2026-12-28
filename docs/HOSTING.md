# Showing the system online for free

The full system is eight containers: web screen, API, two worker pools, scheduler, queue monitor, PostgreSQL with pgvector, and Redis. Measured with `docker stats` after processing the 51 demo papers with the scripted test model, they use under 1 GB of memory together. The hard part is not the size: the workers must keep running in the background, and most free web hosts stop anything that is not answering a request.

| Option | Cost | Always on? | Fits? |
|---|---|---|---|
| **GitHub Codespaces** | Free up to 120 core-hours a month: 60 hours on 2 cores | No, start it for a demo | **Yes, recommended** |
| **Oracle Cloud Always Free server** | Free, asks for a card to sign up | Yes | Yes, but free servers are often sold out |
| Vercel | Free plan | Yes | No: no background workers, PostgreSQL or Redis next to the app |
| Render free plan | Free | Sleeps after 15 minutes | No: 512 MB of memory and no free background workers |
| Hugging Face Docker Spaces | Needs a paid plan | - | No |
| Google Cloud (`infra/`) | **Paid**, also while idle | Yes | The production design, not for a free demo |

Free plans change often. Checked in December 2026: look at the provider's page before you rely on it.

## GitHub Codespaces

**Once:**
1. Create a Gemini API key in a Google project **without billing**, at https://aistudio.google.com/apikey. The free quota is then a hard limit, so a demo cannot cost anything.
2. On GitHub open **Settings > Codespaces > Secrets**, add `GOOGLE_API_KEY`, and give this repository access to it.

**For each demo**, about 15 minutes ahead:
1. On the repository page choose **Code > Codespaces > Create codespace on main** (or open the one you already have).
2. In its terminal run:
   ```bash
   sh scripts/demo.sh
   ```
   The first start builds the image and takes several minutes. It ends by printing two sign-ins.
3. Open the **Ports** tab and open port 8080. Only you can see it. To share the link, right-click the port and choose **Port Visibility > Public**. Visitors still need a sign-in.
4. Upload a few papers from `demo-data/files`, for example every file that starts with `0007_`.

**Afterwards:** `sh scripts/demo.sh stop`, then stop the codespace at https://github.com/codespaces. Delete it if you will not need it for a while, because a stopped codespace still uses the free storage.

A codespace stops by itself when it is idle, so it is a demo on request and not a permanent website.

## An always-on server (Oracle Cloud Always Free or any Linux server)

On a server with Docker, at least 2 cores and 4 GB of memory:
```bash
git clone https://github.com/rakesh-itnal/Invoice-Handling-System.git
cd Invoice-Handling-System
GOOGLE_API_KEY=your-key sh scripts/demo.sh
```
Do not open port 8080 to the internet as it is: sign-ins would travel unencrypted. Put a proxy that adds HTTPS in front, such as Caddy, and open only port 443. This route has not been tried yet.

## What protects it

- **Sign-in:** the demo does not start without `WEB_USERS`. After 10 wrong passwords a name is locked for five minutes.
- **Roles:** the server decides the role. An AP executive gets a 403 on payments above the limit, even when the browser claims to be a manager.
- **Closed ports:** the database, Redis and the API have no public port. The queue monitor answers only on the machine itself.
- **Secrets:** `.env` holds the Gemini key and passwords, and Git ignores it.

**Limits:** everyone who signs in sees the same documents, so use only the fictional demo papers. On a free Gemini key Google may use the text to improve its products.
