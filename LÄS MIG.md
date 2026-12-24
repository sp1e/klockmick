# Klockmick

Håll in knappen på Galaxy Watch, prata och släpp. Wispr Flow på datorn skriver texten där markören står. Klockan kan också spara anteckningar, prata med HK-47, fråga honom om det du har på skärmen och stänga av datorns mikrofon.

## Första gången

Du behöver datorn och klockan på samma wifi (samma nätnamn, även slutet: "5" och "2.4" är två nät), Wispr Flow igång på datorn och administratörsrättigheter för ljudkabeln.

### 1. Ljudkabeln på datorn

Wispr kan bara lyssna på en mikrofon i Windows. VB-CABLE lägger till en virtuell mikrofon som Klockmick spelar din röst i.

1. Öppna https://vb-audio.com/Cable/ och ladda ned Windows-paketet (`VBCABLE_Driver_Pack46.zip` den 20 december 2026).
2. Högerklicka på zip-filen, välj **Extrahera alla** och öppna mappen.
3. Högerklicka på `VBCABLE_Setup_x64.exe` och välj **Kör som administratör**. Klicka på **Install Driver**.
4. Starta om datorn.

På en jobbdator: fråga IT först. VB-CABLE är en drivrutin.

### 2. Appen på klockan

1. Klockan: **Inställningar → Om klockan → Programvaruinformation**. Tryck fem gånger på **Programvaruversion** tills klockan säger att utvecklarläget är på.
2. Klockan: **Inställningar → Utvecklaralternativ**. Slå på **ADB-felsökning**, **Trådlös felsökning** och valet som stänger av automatiskt Wi-Fi (på engelska **Turn off automatic Wi-Fi**).
3. Datorn: dubbelklicka på `Installera på klockan.cmd` i den här mappen och följ frågorna. Du godkänner hemnätet och skriver av två adresser och en sexsiffrig kod från klockan. Stannar det: vad som hände står i `.klockmick\installation.log` i din hemmapp.
4. Datorn: skriv in de 16 siffrorna som Klockmick visar på klockan. Så vet du att det är din klocka som svarar.
5. Klockan: håll ett finger på siffrorna i en sekund när datorn har godkänt koden. Tillåt sedan mikrofonen.
6. Klockan: stäng av **Trådlös felsökning**, **ADB-felsökning** och valet om automatiskt Wi-Fi igen. Slå på Bluetooth om du stängde av det.

Menynamnen följer Samsungs engelska guide. De svenska namnen på just din klocka kan skilja sig något.

### 3. Mikrofonen i Wispr

1. Öppna Wispr Flow på datorn: **Settings → General → Microphone → Change**.
2. Välj **CABLE Output (VB-Audio Virtual Cable)**. Syns den inte: klicka på **Show other devices**.

Kontroll: dubbelklicka på `Starta Klockmick.cmd`. Inget fönster öppnas. En mikrofon visas i aktivitetsfältet bredvid klockan (klicka på pilen ^ om den inte syns). När du öppnar Klockmick på klockan ska den visa "Håll in och prata".

## Varje dag

Klockmick startar med Windows, så du behöver inte starta något på datorn. Öppna Klockmick på klockan, håll in den stora knappen tills klockan vibrerar, prata och släpp.

Under knappen finns fem små ikoner. Tryck på en av dem eller vrid på klockans ring för att byta:

| Ikon | Vad du gör | Vad som händer |
|---|---|---|
| Mikrofon | Håll in och prata | Wispr skriver texten där markören står. Är datorn låst blir det en anteckning i stället. |
| Skärm | Håll in och fråga | När du släpper tar datorn en bild av skärmen med det aktiva fönstret. Klockan visar vad HK-47 hörde och frågar "Skicka med skärmbild?". Tryck på bocken för att skicka eller krysset för att kasta både frågan och bilden. Svaret kommer på klockan. |
| Papper | Håll in och prata | Texten läggs i dagens anteckningsfil. Fungerar också när datorn är låst. |
| Robot | Håll in och fråga | Klockan visar vad HK-47 hörde. Tryck på bocken för att skicka eller krysset för att ångra. Svaret tar ungefär en minut och klockan vibrerar när det kommer. |
| Överstruken mikrofon | Tryck en gång | Datorns mikrofoner stängs av i alla program. Klockan visar "Du är tyst" eller "Du hörs". Två korta vibrationer betyder avstängd, en lång betyder på. |

**HK-47:s röst** spelas upp av sig själv bara när klockans ljud är på. På vibration och ljudlöst visas texten, och du trycker på högtalaren om du vill höra den. HK-47 gör rösten på datorn. Svarar inte taltjänsten där kommer rösten från ElevenLabs och drar av din kvot. Den hämtas först när klockan ska spela den.

På klockan har rösten samma droidklang som på HK-47-sidan. HK-47 lägger in klangen i ljudfilen innan klockan får den.

**Fasta ljud.** Klockan kan spela ett kort klipp vid sju tillfällen. Klippen är dina egna filer (wav eller mp3, högst 400 kB) i `.klockmick\ljud` i din hemmapp, med en mapp per tillfälle:

| Mapp | Klockan spelar klippet när |
|---|---|
| `redo` | du väljer Robot eller Skärm |
| `skickat` | frågan har gått till HK-47 |
| `skarmen` | frågan har gått till HK-47 med en skärmbild |
| `fel` | HK-47 kunde inte svara |
| `antecknat` | anteckningen är sparad |
| `ansluten` | klockan har hittat datorn (högst var tionde minut) |
| `mik-av` | du stänger av datorns mikrofon från klockan |

Ligger flera klipp i en mapp väljer Klockmick ett av dem, aldrig samma två gånger i rad. Klockan är tyst på vibration och ljudlöst, medan du spelar in och medan HK-47:s svar läses upp. Inget ljud följer med Klockmick. Har du KOTOR 1 installerat hämtar kommandot `ljud` under Kommandon tolv av HK-47:s repliker ur spelet. Ta bort en fil eller en mapp för att slippa ett ljud.

**Anteckningarna** ligger i `.klockmick\anteckningar` i din hemmapp, en fil per dag. HK-47 gör om talet till text. Är HK-47 inte igång sparas ljudet krypterat och skrivs ut när den är tillbaka.

**Datorns vanliga mikrofon** fungerar med Wispr som förut. Wispr ska stå kvar på CABLE Output, och Klockmick släpper fram datorns mikrofon när du trycker ned Wisprs tangenter. Det kräver att Klockmick är igång.

## Egna knappar

Du kan lägga upp till sex egna knappar på klockan. En knapp trycker ett kortkommando på datorn, startar ett program eller öppnar en webbadress.

1. Klicka på mikrofonen bredvid datorns klocka och välj **Ändra klockans knappar**. Filen `.klockmick\knappar.json` i din hemmapp öppnas i Anteckningar. Första gången innehåller den sex exempel.
2. Ändra, lägg till eller ta bort rader och spara med Ctrl+S. Klockan har de nya knapparna inom två sekunder. Du behöver inte starta om något.
3. På klockan: tryck på ikonen med fyra rutor längst till höger i bågen. Knapparna visas i stället för den stora knappen. Tryck på en av dem. Knappen blir grön när datorn har skickat tangenterna eller öppnat programmet.

```json
[
  {"namn": "Skrivbord", "tangenter": "win+d"},
  {"namn": "Spela", "tangenter": "spela"},
  {"namn": "Kalkylator", "öppna": "calc.exe"}
]
```

| Fält | Värde |
|---|---|
| `namn` | Texten på knappen, högst 10 tecken |
| `tangenter` | Tangenter med `+` emellan: `ctrl`, `alt`, `shift`, `win` och högst en tangent till |
| `öppna` | Ett program, en fil eller en mapp (hela sökvägen, eller ett programnamn som Windows hittar), eller en adress som börjar med `http://` eller `https://` |
| `argument` | Valfri lista med högst 8 argument, bara till en `.exe` |
| `växla till` | Valfritt: programmets filnamn, till exempel `claude.exe`. Har programmet ett fönster tas det fram. Annars öppnas det som står i `öppna`. |

```json
{"namn": "Claude", "växla till": "claude.exe", "öppna": "claude-desktop.exe"}
{"namn": "Skärmklipp", "tangenter": "lightshot"}
{"namn": "Notetaker", "tangenter": "notetaker"}
```

`"tangenter": "lightshot"` trycker det kortkommando som är inställt i Lightshot. Är Lightshot inte igång startar datorn det först.

`"tangenter": "notetaker"` trycker det kortkommando som är inställt för Notetaker i Wispr Flow. Wispr startar då Notetaker eller går med i ditt möte. Ett tryck till stoppar inte inspelningen, det gör du i Wispr. Är Wispr inte igång säger klockan det.

En knapp har `tangenter` eller `öppna`. Tangenterna heter `enter`, `esc`, `tab`, `mellanslag`, `backspace`, `delete`, `insert`, `home`, `end`, `pgup`, `pgdn`, `vänster`, `höger`, `upp`, `ner`, `spela`, `nästa`, `förra`, `ljud av`, `volym upp`, `volym ner` och `f1` till `f24`. En bokstav eller siffra kräver `ctrl`, `alt` eller `win`, så en knapp kan inte skriva text. I en sökväg skrivs varje bakstreck dubbelt: `"C:\\Program\\app.exe"`.

Ikonen med fyra rutor finns bara när filen har minst en knapp. En knapp som Klockmick inte kan läsa hoppas över, och felet står i loggen och i kommandot `kontroll`. Är datorn låst säger klockan "Datorn är låst" och inget trycks. Saknas programmet eller filen säger klockan "Det gick inte" när du trycker, och kommandona `knappar` och `kontroll` visar vilken knapp det gäller.

Ligger ett fönster som körs som administratör främst kastar Windows tangenterna utan att säga till. Då blir knappen grön fast inget händer: klicka på ett annat fönster och tryck igen. `ctrl+alt+delete` går inte att lägga på en knapp, för Windows tar aldrig emot det från ett program.

## Ikonen i aktivitetsfältet

Klicka på mikrofonen bredvid datorns klocka. I menyn kan du stänga av mikrofonen, öppna anteckningarna och loggen, ändra klockans knappar, välja vilken HK-47 klockan pratar med, pausa, avsluta och bestämma om Klockmick ska starta med Windows.

## Nya versioner på klockan

Klockan frågar själv när datorn har en ny version. Tryck på bocken, så hämtar klockan den från datorn. Utvecklarläget behövs inte. Ibland visar Android en egen ruta först, och då trycker du på **Uppdatera** i den.

Säger klockan "Ingen uppdatering" varje gång: kör `Installera på klockan.cmd` igen som i avsnitt 2 och svara **j** på frågan om det är samma klocka. Parkopplingen blir kvar.

## Skydd

| Risk | Så skyddar Klockmick dig |
|---|---|
| Någon på nätet avlyssnar | Allt går krypterat med TLS 1.3. |
| En falsk dator tar emot din röst | Klockan godtar bara din dators certifikat, jämfört byte för byte, innan den skickar något. |
| En främmande klocka får datorn att skriva | Datorn godtar bara din klockas nyckel. Klockan kan inte lämna ut nyckeln. |
| En annan enhet låtsas vara klockan när du installerar | Du skriver av en kod från klockans skärm. Stämmer den inte godkänner datorn ingen klocka. |
| Klockan ansluter på fel nät | Klockan använder bara wifi och bara adresser på samma lokala nät. Datorn öppnar porten bara på nät du har godkänt. |
| Klockans mikrofon blir kvar öppen | Den är på bara medan du håller in knappen, högst två minuter. Släcks skärmen avslutas inspelningen. |
| Datorns mikrofon öppnas i smyg | Klockmick öppnar den bara medan Wisprs tangenter hålls ned eller Wispr lyssnar, och ljudet går bara till Wispr. |
| Datorns mikrofon blir kvar avstängd | Klockmick slår på den igen när programmet avslutas, och vid nästa start om det kraschade. |
| HK-47 får något du inte menade | Inget skickas förrän du har läst texten på klockan och tryckt på bocken. |
| Skärmbilden visar mer än du tänkt | Klockan säger att en skärmbild följer med innan du godkänner. Fram till dess finns bilden bara i datorns minne. Godkänner du går allt som syns på skärmen till Claude genom HK-47, och HK-47 sparar bilden tillsammans med chatten. |
| En knapp på klockan gör mer än du bestämt | Klockan känner bara till knapparnas namn och skickar bara knappens nummer. Vad knappen gör står i en fil på datorn. En knapp trycker ett kortkommando och kan inte skriva text, startar program utan kommandotolk och öppnar bara adresser med http eller https. Inget trycks på en låst dator eller medan du håller en tangent. |
| En falsk uppdatering | Klockan hämtar bara från din parkopplade dator, jämför kontrollsumman, och Android godtar bara appar signerade med samma nyckel. |
| Texten kommer i fel fönster | Är datorn låst, saknas kabeln eller är Wispr avstängt säger klockan ifrån och datorn skriver inget. Bryts kontakten mitt i en diktering sparas inget ljud till senare. |
| Rösten hörs i högtalarna | Datorn spelar bara upp i en virtuell ljudkabel. |

Det här skyddar inte Klockmick mot: någon som redan styr ditt Windows-konto, och någon på ditt wifi som överbelastar porten så att klockan inte kommer fram. Wispr behandlar ljudet på samma sätt som när du pratar i datorns mikrofon.

Byter du fönster medan du pratar skriver Wispr i det nya fönstret. Låses datorn mitt i en diktering kan Wispr skriva det du hann säga när du låser upp, eftersom Windows inte tar emot tangenter på en låst skärm.

## Kommandon

Öppna en terminal i den här mappen.

Det mesta finns också i ikonens meny. Kontrollera att allt är på plats (trycker inte på några tangenter):

```powershell
python pc\klockmick.py kontroll
```

Godkänn nätet datorn är på, till exempel efter ett routerbyte:

```powershell
python pc\klockmick.py nät
```

Hämta HK-47:s repliker ur ditt eget KOTOR 1 till de fasta ljuden. Hittar Klockmick inte spelet lägger du spelmappen sist på raden:

```powershell
python pc\klockmick.py ljud
```

Visa klockans egna knappar och vad de gör. Första gången skapas filen med exempel:

```powershell
python pc\klockmick.py knappar
```

Ta bort parkopplingen, till exempel om du tappar klockan:

```powershell
python pc\klockmick.py glöm
```

## Om det strular

- **"Datorn når inte klockan" vid installationen:** jämför nätnamnet på klockan (**Inställningar → Anslutningar → Wi-Fi**) med datorns. Skiljer de sig: byt nät på datorn. Är de lika: slå på valet som stänger av automatiskt Wi-Fi under **Inställningar → Utvecklaralternativ** (på engelska **Turn off automatic Wi-Fi**) och stäng av Bluetooth på klockan medan du installerar. Hjälper inte det och båda är på 5-nätet: flytta datorn till 2.4-nätet. Med båda på 5 fick datorn aldrig kontakt när Klockmick provades, med datorn på 2.4 gick det direkt.
- **Klockan söker datorn:** klicka på mikrofonen i aktivitetsfältet. Den översta raden säger vad som är fel. Saknas ikonen: dubbelklicka på `Starta Klockmick.cmd`. Filen fungerar bara i sin egen mapp, så gör en genväg om du vill ha den på skrivbordet. Frågar Windows om brandväggen första gången: tillåt Python på den nätverkstyp som ditt hemnät har. Klickade du bort frågan: öppna **Windows-säkerhet → Brandvägg och nätverksskydd → Tillåt en app genom brandväggen**, klicka på **Ändra inställningar** och kryssa i Python för den nätverkstypen. Mottagaren körs av `pythonw.exe`, som behöver en egen tillåtelse.
- **Ikonen säger "Porten är upptagen":** en äldre Klockmick är igång i ett eget fönster. Stäng fönstret, så tar den nya över inom fem sekunder.
- **"Datorn är upptagen":** en Ctrl-, Alt-, Skift- eller Windows-tangent hålls nere, eller så pågår en diktering.
- **"Ljudkabeln saknas":** starta om datorn efter installationen av VB-CABLE.
- **Ingen text men klockan säger "Skickat":** Wispr lyssnar på fel mikrofon, se avsnitt 3.
- **Wispr hör inte datorns vanliga mikrofon:** kontrollera att Klockmick är igång och att **Släpp fram datorns mikrofon till Wispr** är ikryssat i menyn.
- **"Ingen skärmbild":** datorn kunde inte läsa skärmen. Försök igen, och titta annars i loggen.
- **"Fel på datorn" när du frågar om skärmen:** klockan har kvar version 1.1. Svara ja när den frågar om den nya versionen.
- **"HK-47 svarar inte":** HK-47 är inte igång, eller så är fel port vald i menyn.
- **Något annat:** välj **Öppna loggen** i menyn. Det du säger skrivs aldrig i loggen.

## Filer

- `pc\` är mottagaren. Den kräver Python 3.10 eller senare, och installationen kräver paketen `cryptography` och `cffi`.
- `klocka\` är klockappens källkod och `Klockmick.apk` den färdiga appen. `python bygg.py` bygger om den.
- `test\` innehåller testerna: `python -m pytest test`.
- Nycklar, parkoppling, anteckningar, inställningar och logg ligger i `.klockmick` i din hemmapp. Dela aldrig den mappen.

Idén kommer från WristMic (MIT-licens). Koden här är skriven från grunden.
