# Lotto Helper (Korean Lotto 6/45)

[한국어](README.md) | **English**

A personal tool for the Korean Lotto 6/45 (Donghaeng Lottery). It downloads the past winning
numbers, shows statistics, generates number combinations that match your conditions, saves them,
and checks them against the draw results. It is a Streamlit web app that runs only on your own PC
and is used in a browser window.

The user interface is in Korean only.

> **This program does not improve your odds of winning.**
> Every lotto draw is an independent random draw, so every combination has the same chance.
> Hot and cold numbers, the settings recommendation, and avoiding numbers you already bought are
> there to make picking numbers more fun, and differences between recommended settings are mostly
> chance. Play only with money you can afford to lose.

## Screens

The sample records shown on the last screen are made-up numbers, not real purchases.

| Winning number analysis | Settings recommendation |
|---|---|
| ![Winning number analysis](docs/screenshots/screen_analysis.png) | ![Settings recommendation](docs/screenshots/screen_recommend.png) |

| Number generation | Saved records and result check |
|---|---|
| ![Number generation](docs/screenshots/screen_generate.png) | ![Saved records and result check](docs/screenshots/screen_records.png) |

## Features

The screens are meant to be used in the order of the left menu.

1. **Winning number analysis** — downloads all past winning numbers and shows statistics such as
   how often each number has been drawn.
2. **Settings recommendation (recent results)** — calculates which generation settings (minimum,
   maximum, hot numbers, cold numbers) would have scored best over the last 5 or 10 weekly draws,
   and applies the one you choose to the generation screen.
3. **Number generation** — makes as many combinations as you want from the range you set, each
   with 6 main numbers and 1 spare.
   - You can require some of the hot-number candidates in every set, or exclude cold numbers.
   - You can draw only combinations that do not overlap much with numbers you already bought
     (read from the QR code on a photo of the receipt, or typed in).
   - You can send a receipt photo straight from your phone (see 'Sending a receipt from your
     phone' below).
   - Generated combinations are saved to a records file. Saving to Excel is a secondary feature.
4. **Saved records and result check** — compares each saved combination with the draw of the week
   it was saved in, and shows its prize rank.

## Sending a receipt from your phone

1. On the number generation screen, open '구매한 번호와 다른 조합으로 뽑기' (draw combinations
   different from bought numbers) and turn on **📱 핸드폰으로 찍어서 넣기** (enter by phone photo).
2. With a phone connected to the **same Wi-Fi** as the PC, scan the QR code on the screen with the
   camera.
3. Take a photo of the receipt on the page that opens on the phone. The numbers appear on the PC
   screen right away.

If the page does not open on the phone, the cause is usually Windows Firewall. Press the
**🛡️ 방화벽에서 허용하기** (allow in firewall) button in the same place and answer 'Yes' in the
approval window. This adds one rule that lets devices on the same network reach this program
only, and '허용 규칙 지우기' (remove the allow rule) undoes it.

- The QR code contains a password that changes every time the program starts, so other devices
  cannot open the app without it. Other devices can open only the receipt upload page.
- It does not work on Wi-Fi that blocks connections between devices, such as in cafes or offices,
  or while a VPN that blocks local connections is on. In that case, move the photo to the PC and
  upload it there.

## How to run (Windows)

Python 3 must be installed.

1. Run `setup.bat` — creates a virtual environment and installs the required packages (first time
   only).
2. Run `run.bat` — starts the program and opens a browser window.

The virtual environment and temporary files are created in `C:\PY_venvs\Excel lotto`. They are
kept outside the project folder on purpose, so that the project works even inside a synced folder
such as OneDrive. To change the location, edit the `ENV_ROOT` value in the three bat files.

To run it directly:

```powershell
pip install -r requirements.txt
```

```powershell
streamlit run lotto_app.py
```

A ready-made `LottoHelper.exe` is available on the
[Releases](https://github.com/system07uk/lotto-helper/releases) page.

## Building the exe

Running `build_exe.bat` creates `dist\LottoHelper.exe` (takes 5 to 15 minutes).
The single exe runs on another PC by itself. The first start takes about 10 to 30 seconds.

## Files it creates

The program creates the following files where it runs (next to the exe when run as an exe).
They are personal data and are not included in this repository (see `.gitignore`).

| File | Contents |
|---|---|
| `lotto_history.csv` | Downloaded past winning numbers (included in the repository) |
| `lotto_records.csv` | Saved generated numbers and bought numbers |
| `lotto_settings.json` | The last settings of each screen |
| `로또번호관리.xlsx` | Numbers exported to Excel (secondary feature) |

## Things to know

- **Winning numbers are fetched in an unofficial way.** Donghaeng Lottery does not offer a public
  API, so the program calls the address its results page uses internally. Fetching may stop
  working if the site changes. Downloaded numbers are stored in `lotto_history.csv` and reused.
  Please use it in a way that does not burden the site.
- This is a personal hobby project with no connection to Donghaeng Lottery or the Korea Lottery
  Commission.
- Always confirm whether you won on the official Donghaeng Lottery site or at a retailer.
- A receipt photo contains a QR code and a serial number. Do not post it anywhere public.

## Documentation

The development process and design are described in
[개발백서_로또도우미.md](개발백서_로또도우미.md) (Korean).

## License

[MIT License](LICENSE)
