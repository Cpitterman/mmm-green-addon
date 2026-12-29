# Manage My Mikvah add-on for Home Assistant

Connects a mikvah's Home Assistant Green to the Manage My Mikvah platform.

- **Nothing is opened at the mikvah.** The Green calls out to the platform and stays connected.
- **Pairing:** start the add-on, open its page, and type the 8-letter code it shows on the mikvah's page in Manage My Mikvah (installer only).
- **Each Green has its own key**, made when it is paired and kept only on that Green. The installer can cut a Green off at any time.
- **Home Assistant's own key never leaves the Green.**
- **If the internet drops,** Home Assistant keeps running the building; the add-on reconnects and catches up by itself.

This repository holds code only: no keys, passwords, customer names or addresses, ever.

## Install

Settings → Add-ons → Add-on store → ⋮ → Repositories → add this repository's address. Then install **Manage My Mikvah** and start it.
