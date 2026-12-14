# Changelog

## 1.1.0

- First release as a Home Assistant app. The booking page and bookings live on Home Assistant, so they keep working while FPP is powered off.
- Messages are sent to FPP's overlay API over the network at the booked time. If FPP is off, a waiting message is retried for a few minutes, then skipped.
- Optional one-time import of settings and bookings from the Show Greetings FPP plugin, which then turns off the plugin's own booking page and display.
- New setting: "What visitors should watch" (for example "the chimney"), used in the booking page text.
