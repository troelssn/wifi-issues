# Prompten appen er bygget efter

Kilde: [ai-savvy.dk: Internetproblemer og mesh-punkter](https://ai-savvy.dk/blog/internetproblemer-mesh-punkter-claude-prompt). Du kan også indsætte den direkte i Claude Code og få en tekniker, der måler og forklarer undervejs.

```text
Jeg vil have tjekket mit hjemmenetværk. Du skal være min netværkstekniker: mål, forklar, og kom med forslag til forbedringer.

Det skal du undersøge:
1. Internetforbindelsen: download, upload og svartid. Sammenlign med det, jeg betaler for (spørg mig om hastigheden på mit abonnement).
2. Routeren: find den på nettet, se hvad den er for en, om den er opdateret, og hvor hurtigt den svarer.
3. Wi-Fi: signalstyrke, hvor jeg sidder nu, hvilken kanal og hvilket bånd jeg er på, og hvilken kryptering nettet bruger.
4. Enhederne: find alt, der er koblet på mit net. Fortæl mig i almindeligt sprog, hvad hver enhed er, om forbindelsen til den er god, om den er opdateret, og om der er noget ved sikkerheden, jeg bør kigge på.
5. Rum for rum: hjælp mig med at måle hastighed og signal i hvert rum, så jeg kan se, hvor dækningen er dårlig.

Regler:
- Du må kun læse og måle. Du må ikke ændre noget på routeren eller på nogen enhed, og du må ikke gætte adgangskoder.
- Brug kun værktøjer, der allerede ligger på min computer. Intet skal installeres.
- Alt bliver på min computer. Send ikke oplysninger om mit net andre steder hen.
- Sig tydeligt, hvad du ikke kan se udefra, og hvor jeg selv skal kigge (fx i routerens eller enhedens app).

Sådan vil jeg have svaret:
- Saml det hele på en flot, lokal side, jeg kan åbne i browseren: en samlet dom øverst (God, Middel eller Dårlig), live signal og svartid, mine rum-målinger som bjælker, og et kort pr. enhed med farvede prikker for forbindelse, opdatering og sikkerhed.
- Slut med en prioriteret liste: de tre til fem ting, der vil forbedre mit net mest. Skriv for hver, hvad jeg skal gøre, hvor svært det er, og hvad jeg får ud af det. Det kan være at flytte routeren, flytte et mesh-punkt, sætte kabel i, skifte en adgangskode eller opdatere en enhed.

Jeg er ikke tekniker, så forklar alt i almindeligt sprog. Hvis du kan køre ting på min computer, så gør det selv, og vis mig resultatet. Hvis du ikke kan, så giv mig én kommando ad gangen, som jeg kan kopiere ind, og bed mig sende resultatet tilbage. Spørg først, om jeg har Mac eller Windows.
```

## Svar givet indtil nu

- Styresystem: Windows
- Abonnement: Waoo Fiber Extra 1000/1000 (standard i `netcheck.py`, kan ændres på siden)
