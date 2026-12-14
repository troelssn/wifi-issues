# wifi-issues

En lokal netværksmåler til hjemmenettet. Den finder ud af, om ustabilt internet skyldes forbindelsen, routeren eller mesh-punkternes placering. Du går rundt i huset og måler rum for rum.

Idéen kommer fra [ai-savvy.dk: Internetproblemer og mesh-punkter](https://ai-savvy.dk/blog/internetproblemer-mesh-punkter-claude-prompt). Fuldt WiFi-signal betyder kun, at du har god kontakt til det nærmeste mesh-punkt. Det siger intet om, hvor godt det punkt selv er forbundet videre til hovedpunktet.

## Webversion

**https://troelssn.github.io/wifi-issues/**: virker i enhver browser, også på telefonen. Den måler download, upload og svartid rum for rum, og du vælger selv, hvor mange WiFi-streger enheden viser. En hjemmeside kan ikke læse signal, mesh-punkt, router eller enheder, så det kræver den fulde version nedenfor. Koden ligger i `docs/index.html`, og målingerne gemmes kun i browseren.

## Fuld version (Windows)

Hent koden (grøn "Code"-knap > Download ZIP, eller `git clone https://github.com/troelssn/wifi-issues`), og kør i mappen:

```powershell
python netcheck.py
```

Skriv dit abonnements hastighed øverst på siden, så appen kan sammenligne.

Siden åbner på http://127.0.0.1:8765. Det kræver Windows og Python 3.10 eller nyere. Kun standardbiblioteket bruges, så der skal intet installeres.

Hvis WiFi-signalet ikke kan læses, kræver Windows at **Placering** er slået til: *Indstillinger > Privatliv og sikkerhed > Placering*, også for skrivebordsapps.

## Hvad den måler

| Område | Hvordan |
|---|---|
| Internet | Download og upload mod speed.cloudflare.com og ping til 1.1.1.1. Sammenlignes med din abonnementshastighed. |
| Router | Standard-gateway, svartid og navnet fra routerens login-side. |
| WiFi | `netsh wlan show interfaces`: signal (dBm), kanal, bånd, kryptering og hvilket mesh-punkt (BSSID) du er på. |
| Enheder | Ping-scan af /24-nettet, `arp -a`, navneopslag og et tjek af få risikable porte (Telnet, FTP, RDP, VNC). |
| Rum for rum | Hver måling gemmer signal, mesh-punkt, svartider og hastighed under rummets navn. |

Siden viser en samlet vurdering (God / Middel / Dårlig), live signal og svartid, rummene som søjler, et kort over enhederne med farveprikker og 3 til 5 prioriterede råd.

## Regler

- Værktøjet læser og måler kun. Det ændrer intet på routeren eller andre enheder, og det gætter ikke adgangskoder.
- Alle målinger ligger lokalt i `data/`, som ikke kommer med i git.
- Hastighedstesten henter og sender fyldedata til Cloudflares testserver. Der sendes ingen oplysninger om dit net, men det er den eneste trafik, der forlader huset.
- Over WiFi er 40-70 % af en 1000 Mbit-fiberforbindelse normalt. Den fulde hastighed ses kun med kabel.

Se `PROMPT.md` for den prompt, appen er bygget efter.
- Firmware og opdateringer kan ikke ses udefra. De skal tjekkes i routerens eller enhedens app.

## Tips til placering

1. Sæt hovedpunktet centralt, eller forbind det med kabel.
2. Placér hvert mesh-punkt der, hvor signalet *fra hovedpunktet* stadig er bedre end ca. -60 dBm, og ikke midt i det rum der har dårlig dækning.
3. Mål igen og sammenlign søjlerne.
