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


## When the internet is down

The platform sends this Green a plan of the next two weeks: at each time, which lights, thermostats and locks to set (Open, Close, Shabbos and Yom Tov, timed triggers). It is signed for this mikvah only and runs out after two weeks. If the platform can't be reached for more than a minute, the add-on follows the plan by itself, and it runs the sensor triggers (too cold, too hot, leak) all the time. When the internet is back, the platform takes the building as it is (nothing flips to catch up) and gets a list of what was done offline.

If the power and the internet were both out, the Green may not know the time; it then holds everything as it is until it reaches the platform again.

The plan holds times and device settings only: no scenes, users, logins or customer details.
