# Licence desk (for the seller only)

This folder isn't packed into the installer. Never give it, or the desk folder it makes, to a buyer.

A buyer gets **two keys, one for each of two PCs**. A key is a small `.licence` file, signed twice (Ed25519 and
ML-DSA-65). CLIPFORGE checks it on the PC, without the internet.

## Once

On a PC that stays offline, with the backend's Python environment:

```bash
python tools/licences/licence_desk.py keygen --desk /path/to/desk
```

Copy the desk folder to two encrypted USB drives. If the secret keys are lost, no new licences can be made for copies
already sold. If they leak, anyone can make licences. `public-keys.json` is the only file that goes to the build:

```bash
CLIPFORGE_LICENCE_PUBLIC_KEYS=/path/to/public-keys.json installer/windows/build.sh
```

Without that setting the build prints `Licence check: OFF`, and the copy runs for anyone.

To leave out the readable source, compile the packed copy with `tools/protect/compile_backend.py` **after** the public
keys are in it. A Windows copy has to be compiled on Windows; the installer build doesn't do that yet.

## For each sale

The buyer installs CLIPFORGE and sends the request code it shows.

| When | Command after `licence_desk.py` |
|---|---|
| First PC | `issue --desk DESK --customer "Name" --request CODE` (add `--years 2` or `--forever`; one year otherwise) |
| Second PC | `issue --desk DESK --licence CF-2026-000001 --request CODE` |
| A PC was replaced | `move --desk DESK --licence CF-2026-000001 --pc 1 --request CODE` |
| Renewal | `renew --desk DESK --licence CF-2026-000001` |
| What was sold | `list --desk DESK` |

Send the file it names back to the buyer.

## Good to know

- A key follows the mainboard: a new disk or a fresh Windows keeps working, another PC doesn't.
- After `move`, the old PC keeps working until the licence's end date. An offline app can't be switched off from afar.
- The licence check is only as strong as the code around it. Sell compiled, signed builds.
