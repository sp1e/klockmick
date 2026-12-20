# Klockmick

Håll in knappen på Galaxy Watch, prata och släpp. Wispr Flow på datorn skriver texten där markören står.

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

Kontroll: dubbelklicka på `Starta Klockmick.cmd`. Fönstret ska visa "Klockan är ansluten" när du öppnar appen på klockan, och klockan ska visa "Håll in och prata".

## Varje dag

1. Dubbelklicka på `Starta Klockmick.cmd` och låt fönstret vara öppet.
2. Ställ markören där texten ska in.
3. Öppna Klockmick på klockan. Håll in knappen tills klockan vibrerar, prata och släpp.

Vill du diktera med datorns vanliga mikrofon: högerklicka på Wisprs lilla flytande fält, välj **Microphone** och byt. Byt tillbaka till CABLE Output när du ska använda klockan.

## Skydd

| Risk | Så skyddar Klockmick dig |
|---|---|
| Någon på nätet avlyssnar | Allt går krypterat med TLS 1.3. |
| En falsk dator tar emot din röst | Klockan godtar bara din dators certifikat, jämfört byte för byte, innan den skickar något. |
| En främmande klocka får datorn att skriva | Datorn godtar bara din klockas nyckel. Klockan kan inte lämna ut nyckeln. |
| En annan enhet låtsas vara klockan när du installerar | Du skriver av en kod från klockans skärm. Stämmer den inte godkänner datorn ingen klocka. |
| Klockan ansluter på fel nät | Klockan använder bara wifi och bara adresser på samma lokala nät. Datorn öppnar porten bara på nät du har godkänt. |
| Mikrofonen blir kvar öppen | Mikrofonen är på bara medan du håller in knappen, högst två minuter. Släcks skärmen avslutas dikteringen. |
| Texten kommer i fel fönster | Är datorn låst, saknas kabeln eller är Wispr avstängt säger klockan ifrån och datorn skriver inget. Bryts kontakten sparas inget ljud till senare. |
| Rösten hörs i högtalarna | Datorn spelar bara upp i en virtuell ljudkabel. |

Det här skyddar inte Klockmick mot: någon som redan styr ditt Windows-konto, och någon på ditt wifi som överbelastar porten så att klockan inte kommer fram. Wispr behandlar ljudet på samma sätt som när du pratar i datorns mikrofon.

Byter du fönster medan du pratar skriver Wispr i det nya fönstret. Låses datorn mitt i en diktering kan Wispr skriva det du hann säga när du låser upp, eftersom Windows inte tar emot tangenter på en låst skärm.

## Kommandon

Öppna en terminal i den här mappen.

Kontrollera att allt är på plats (trycker inte på några tangenter):

```powershell
python pc\klockmick.py kontroll
```

Godkänn nätet datorn är på, till exempel efter ett routerbyte:

```powershell
python pc\klockmick.py nät
```

Ta bort parkopplingen, till exempel om du tappar klockan:

```powershell
python pc\klockmick.py glöm
```

## Om det strular

- **"Datorn når inte klockan" vid installationen:** jämför nätnamnet på klockan (**Inställningar → Anslutningar → Wi-Fi**) med datorns. Skiljer de sig: byt nät på datorn. Är de lika: slå på valet som stänger av automatiskt Wi-Fi under **Inställningar → Utvecklaralternativ** (på engelska **Turn off automatic Wi-Fi**) och stäng av Bluetooth på klockan medan du installerar. Hjälper inte det och båda är på 5-nätet: flytta datorn till 2.4-nätet. Med båda på 5 fick datorn aldrig kontakt när Klockmick provades, med datorn på 2.4 gick det direkt.
- **Klockan söker datorn:** kontrollera att fönstret säger "Lyssnar på". Frågar Windows om brandväggen första gången: tillåt Python på den nätverkstyp som ditt hemnät har.
- **"Datorn är upptagen":** en Ctrl-, Alt-, Skift- eller Windows-tangent hålls nere, eller så pågår en diktering.
- **"Ljudkabeln saknas":** starta om datorn efter installationen av VB-CABLE.
- **Ingen text men klockan säger "Skickat":** Wispr lyssnar på fel mikrofon, se avsnitt 3.

## Filer

- `pc\` är mottagaren. Den kräver Python 3.10 eller senare, och installationen kräver paketen `cryptography` och `cffi`.
- `klocka\` är klockappens källkod och `Klockmick.apk` den färdiga appen. `python bygg.py` bygger om den.
- `test\` innehåller testerna: `python -m pytest test`.
- Nycklar och parkoppling ligger i `.klockmick` i din hemmapp. Dela aldrig den mappen.

Idén kommer från WristMic (MIT-licens). Koden här är skriven från grunden.
