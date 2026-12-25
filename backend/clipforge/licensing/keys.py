"""The public halves of the seller's two licence keys (base64), written here by the installer build.

Both are empty in the repository: such a copy (development, tests, Docker) asks for no licence. A copy that
is sold is built with ``CLIPFORGE_LICENCE_PUBLIC_KEYS`` (installer/windows/build.sh), and then does.
Public keys can only check a licence, never make one, so nothing here is a secret.
"""

ED25519_PUBLIC = ""
ML_DSA_65_PUBLIC = ""
