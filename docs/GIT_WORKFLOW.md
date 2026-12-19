# Git Workflow — Conflict-free

## Setup (ek dev, ek baar)
```bash
git init && git add . && git commit -m "init monorepo" && git branch -M main
git remote add origin <repo-url> && git push -u origin main
```
GitHub par `main` protect karein (PR required). Baaki sab `git clone`.

## Branches (1 dev = 1 branch)
`dev1/mcp-data` · `dev2/buyer` · `dev3/supplier-logistics` · `dev4/platform` · `dev5/frontend`
Chhota kaam alag ho to: `dev2/buyer-walkaway-fix` (main se).

## Conflict kyun nahi aayega
1. **Folder ownership** (`docs/TEAM.md`, `.github/CODEOWNERS`): apne folder ke bahar edit nahi.
2. **Contracts frozen** (`docs/CONTRACTS.md`): naya field add karna theek; rename/delete nahi.
3. **Requirements alag**: apni packages `requirements/devN.txt` mein, root `requirements.txt` mein nahi.
4. **`shared/` sirf Dev4**: kuch chahiye to Dev4 ko message.
5. **Chhote commits, baar baar rebase.**

## Roz ka routine
```bash
git checkout dev2/buyer
git fetch origin
git rebase origin/main          # ya: git merge origin/main
python scripts/smoke_test.py    # PASS?
git add services/buyer && git commit -m "buyer: smarter concession"
git push -u origin dev2/buyer   # phir PR -> main
```
**Har 1–2 ghante** `git fetch && git rebase origin/main`. Conflict aaye to abort nahi karein, file kholein, `<<<<` hatayein,
`git add <file> && git rebase --continue`. Samajh na aaye to us file ke owner ko bulayein.

## PR rules
- Title: `devN: kya kiya`. Chhota PR (< 300 lines) jaldi merge.
- Merge se pehle: smoke test PASS, aur apne folder ke bahar changes **nahi**.
- Merge order (agar ek saath): **Dev1 → Dev3 → Dev2 → Dev4 → Dev5** (data/agents pehle, platform, phir UI).
- Merge Dev4 karega (ya reviewer); self-merge sirf emergency mein.

## Agar kisi ko dusre ke folder mein change chahiye
Issue/message → owner ko batayein → owner kare. Ya chhota PR owner ko tag karke.

## Emergency (demo se pehle)
`git tag demo-ready` jab sab theek ho. Rollback: `git checkout demo-ready`.
Last 2 ghante: **feature freeze**, sirf bug fixes.
