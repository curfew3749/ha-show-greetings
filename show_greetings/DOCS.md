# Show Greetings

Visitors to your light show open a booking page on their phone, type a name (and, if you like,
a gift idea), pick a message style and a time. At that time the message scrolls on a pixel
overlay model in your Falcon Player (FPP) show:

> Important announcement from the North Pole! Breaking news: Johnny ate Santa's cookies!
> I know you've been really wanting a toy truck for Christmas! Merry Christmas from our family!

The booking page runs on Home Assistant, so it stays up when FPP is switched off for the day.

## Setup

1. **Options:** set `fpp_host` to your FPP's address (for example `192.168.1.50` or `fpp.local`).
   Set `admin_url` to this app's admin address on your network, for example
   `http://192.168.1.10:8900`. It's used for the Approve and Deny links in alerts; leave it
   blank if you don't use alerts.
2. **Start** the app and open **Show Greetings** from the sidebar.
3. Under **Display**, pick the **overlay model** to draw on (a matrix works best), the font,
   size and speed. Use **Show it now** to try a message on your display. For a sign about
   10 pixels tall, ALL CAPS at size 12–13 reads best.
4. Set your **show schedule** and when greetings play. The schedule box lists the exact times
   visitors will be offered.
5. Fill in **What visitors should watch** (for example "the chimney"), the show name, the
   announcement, the closing line and the phrases.

## Putting the booking page on the internet

Visitors' phones aren't on your network, so the booking page (port **8899**) has to be published.
**Publish only port 8899.** The admin page (8900) has no password, so keep it on your home network.

The easiest way is a free Cloudflare Tunnel. With the **Cloudflared** app, add an extra host:

```yaml
additional_hosts:
  - hostname: lights.example.com
    service: http://HOME-ASSISTANT-IP:8899
```

Then put `https://lights.example.com/` in **Public booking address** and print the yard-sign
QR code from the admin page. Tailscale Funnel or ngrok work too.

Anyone with the link can send a request. Requests can wait for your approval
(**I approve each name first**), a word filter checks names and gift ideas, and each visitor
is limited to a few requests an hour.

## Alerts

Set **Notify URL** to a Home Assistant webhook (for example
`http://HOME-ASSISTANT-IP:8123/api/webhook/show-greetings-1234`). Each new request POSTs JSON:

```json
{"event": "new_booking", "id": 12, "name": "Johnny", "date": "2026-12-14", "time": "19:35",
 "when": "Monday, December 14 at 7:35 PM", "status": "pending", "category": "Funny",
 "gift": "a toy truck", "message": "…", "admin_url": "…", "approve_url": "…", "deny_url": "…"}
```

An automation can turn that into a phone notification with Approve and Deny buttons that open
`approve_url` and `deny_url`.

## When FPP is off

Bookings are still taken. At the booked time the app sends the message to FPP. If FPP can't
be reached, it keeps trying for a few minutes in case FPP comes back, then skips that message.

## Moving from the FPP plugin

If you used the **Show Greetings** FPP plugin, leave `import_from_fpp_plugin` on. The first time
FPP is reachable, the app copies the plugin's settings and bookings, then turns off the plugin's
booking page and display so nothing shows twice. Point your tunnel at this app instead of FPP.
If you'd rather keep using the plugin's display, turn the option off before starting the app.

## Privacy

Visitors' first names, gift ideas, messages and IP addresses (used for the hourly limit) are
stored in this app's data folder on Home Assistant. Delete bookings from the admin page at any
time.
