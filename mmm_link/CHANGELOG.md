## 0.2.1
- Fix: on a real Green the add-on couldn't sign in to Home Assistant. It now also finds its key where the Home Assistant base image keeps it, and the log says why if Home Assistant still refuses.

## 0.2.0
- Keeps the platform's two-week plan (signed, numbered, with an expiry) and follows it by itself when the internet is down for more than a minute. A light switched by hand stays that way until a planned step changes it.
- Runs the mikvah's sensor triggers (too cold, too hot, leak, humidity) on the Green, online or not, with the same Shabbos rules as the platform.
- After a power cut with no internet the time can't be trusted, so nothing timed runs until the platform is reached again.
- Reports what it did while offline when the internet is back. Cutting the Green off wipes its plan.

## 0.1.0
- First version: pairing with a code, the link to the platform, lights, switches, fans, thermostats, locks and sensors.
