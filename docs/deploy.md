# Live deployment (Oracle Cloud Always Free)

The public copy answers questions only. It has no GitHub tokens, so it cannot change any
repository. Only ports 80 and 443 (Caddy, HTTPS) are open to the internet. The backend,
Neo4j, Qdrant and Ollama listen only inside the server.

## 1. Create the server (Oracle console)

1. Sign up at cloud.oracle.com (Always Free; a card is asked for identity checks only).
2. **Make an SSH key** on your Mac, if you have none:
   `ssh-keygen -t ed25519 -f ~/.ssh/codegraph_oracle`
3. **Compute → Instances → Create instance:**
   - **Image:** Canonical Ubuntu 24.04.
   - **Shape:** Ampere `VM.Standard.A1.Flex` with 4 OCPUs and 24 GB memory (all of the free ARM allowance).
   - **Boot volume:** 100 GB (the free tier allows up to 200 GB in total).
   - **Public IP:** assign a public IPv4 address.
   - **SSH key:** paste the contents of `~/.ssh/codegraph_oracle.pub`.

   If it says "out of capacity", try another availability domain or try again later.
4. **Networking → the instance's subnet → Security list → Add ingress rules:**
   TCP 80 and TCP 443 from `0.0.0.0/0`.

## 2. Set up CodeGraph on it

```bash
ssh -i ~/.ssh/codegraph_oracle ubuntu@<public ip> 'bash -s' < deploy/server-setup.sh
```

The script:
- installs Docker and opens ports 80 and 443 in the server's own firewall;
- clones the project and writes `.env` with a new random Neo4j password;
- runs `docker compose up -d` with the `ollama` and `public` profiles.

The first start pulls the models (about 5 GB) and loads the graph. Watch it with:

```bash
ssh -i ~/.ssh/codegraph_oracle ubuntu@<public ip> \
  'sudo docker compose -f ~/codegraph/docker-compose.yml logs -f setup'
```

The site is then at `https://<ip with dashes>.sslip.io`, for example
`https://129-146-1-2.sslip.io`. sslip.io is a free name that points at the IP inside it,
so Caddy can get a Let's Encrypt certificate without a domain.

## Updating

Run the same setup command again. It pulls the new code and restarts what changed.

## Notes

- Answers are slower than on a Mac with a GPU: the server has 4 ARM cores and no GPU.
- The fixer is off on the server by design: approving a change must not be possible for
  anyone who finds the link.
