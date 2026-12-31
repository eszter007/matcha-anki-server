# matcha-anki-server

The sync server for the [Matcha Flashcards app](https://github.com/eszter007/dessen-matcha-plugins/tree/main/plugins/flashcards), a plugin for e-readers that run [matcha-reader](https://github.com/eszter007/matcha-reader), [CrossPoint](https://github.com/crosspoint-reader/crosspoint-reader) or another CrossPoint fork with Dessen 0.2 plugin support.

With it you review your Anki and Migaku decks on the e-reader, and your reviews go back to Anki and Migaku. Anki desktop does not have to be running: the server keeps its own Anki collection and syncs it with AnkiWeb or your own Anki sync server.

The server also prepares the cards for the app. It sends only the CSS each card uses, leaves out buttons, scripts and hidden menus, and scales pictures and converts them to black and white for the screen.

You do not need this server to review a word list or the words you saved in matcha. The app reads those from the SD card.

You also do not need it to sync Anki on your computer with the SD card. The Anki add-on **Sync with Flashcards Plugin** does that: see [the app's guide](https://github.com/eszter007/dessen-matcha-plugins/blob/main/plugins/flashcards/docs/GUIDE.md#sync-with-the-sd-card). Its code is in [`addon`](addon), because it prepares the cards with the same code as this server.

## What you need

- An e-reader with the [Flashcards app](https://github.com/eszter007/dessen-matcha-plugins/releases) installed and a saved Wi-Fi network. The app needs a board with PSRAM.
- A computer or server that is always on: a NAS, a Raspberry Pi, a home server, or a small cloud VM.
- Docker.
- An AnkiWeb account for your Anki decks, a Migaku account for your Migaku decks, or both. Without AnkiWeb the server keeps its own Anki collection, filled only by the app.

## Run it with Docker

The server is a small program. It runs on a computer that is always on, for example a NAS or a Raspberry Pi (64-bit system).

1. Install [Docker](https://docs.docker.com/get-started/get-docker/) on that computer.
2. Make a new folder there, for example `matcha-server`.
3. Open [docker-compose.yml](https://raw.githubusercontent.com/eszter007/matcha-anki-server/main/docker-compose.yml) and save it in that folder (Windows: Ctrl+S, Mac: Cmd+S). The file must be named `docker-compose.yml`.
4. In the same folder, make a text file named `.env`. The name starts with a dot and has no `.txt` at the end. Put this in it, with your own details between the quotes:

   ```
   MATCHA_TOKEN='make-up-a-long-password'
   ANKIWEB_USERNAME='you@example.com'
   ANKIWEB_PASSWORD='your-ankiweb-password'
   MIGAKU_EMAIL='you@example.com'
   MIGAKU_PASSWORD='your-migaku-password'
   TZ='Europe/Berlin'
   ```

   - `MATCHA_TOKEN` is a new password that you make up, with at least 16 letters and numbers. Later you enter the same one in the app as **Server Key**.
   - Only Anki? Delete the two `MIGAKU` lines. Only Migaku? Delete the two `ANKIWEB` lines.
   - Migaku works only if you sign in there with email and password, not with Google or Apple.
   - `TZ` is your time zone.
5. Open a terminal in that folder and run:

   ```
   docker compose up -d
   ```
6. Wait a minute. Then open `http://<address of that computer>:8080/health` in a browser, for example `http://192.168.1.2:8080/health`. If you see `"ok":true`, the server is running.

Use this address only in your home network. For access from outside, see [below](#reaching-it-from-outside-your-home). Your cards are kept in the folder `data` next to the two files.

The image runs on x86-64 and ARM64 (Raspberry Pi 3 and newer with a 64-bit system). To run your own changes, clone this repository and build the image with `docker build -t ghcr.io/eszter007/matcha-anki-server:latest .`.

## Updating

Run this in the folder with `docker-compose.yml`:

```
docker compose pull
docker compose up -d
```

Your collection in `./data` and your `.env` stay. If your `docker-compose.yml` has the line `build: .`, or the server does not start on Linux, first replace the file with the [current one](https://raw.githubusercontent.com/eszter007/matcha-anki-server/main/docker-compose.yml). On Google Cloud, see [below](#google-cloud).

Once a day the server asks GitHub if there is a newer [release](https://github.com/eszter007/matcha-anki-server/releases). If there is, it says so in its log (`docker compose logs`) and at `/health`:

```
{"ok":true,"version":"0.1.1","update":"0.1.2"}
```

It does not install anything by itself. The check is on by default. To turn it off, add `UPDATE_CHECK=off` to `.env`.

## Set up the Flashcards app

1. Open Flashcards on the e-reader and choose the settings icon at the top right.
2. Open **Flashcards Sync** and enter:
   - **Server Address:** `http://<server address>:8080`, or your `https://` address (see [below](#reaching-it-from-outside-your-home)).
   - **Server Key:** your `MATCHA_TOKEN`.
   - **Anki Decks** or **Migaku Decks:** the decks to sync, separated by commas, with the same names as in Anki or Migaku.
3. Choose **Test Connection**.
4. Go back to the deck list and choose **Sync Flashcards**.

The first sync loads all cards and can take long for a big deck. Later syncs load only what changed.

If you have words saved in matcha, a sync moves them to Anki, into decks such as `Matcha::Deutsch`. **Mined Words To** in the app chooses Anki (the default) or Migaku.

In Anki these cards look like the ones in the app: the word on a spine, the sentence beside it. Flashcards 0.1 created the note type (**Matcha sentence**) without this design. The server adds it at the next sync, unless you changed the note type's template or styling yourself.

The app's [guide](https://github.com/eszter007/dessen-matcha-plugins/blob/main/docs/USER_GUIDE.md#flashcards) explains the rest.

## Syncing with AnkiWeb

Each sync also syncs the server with AnkiWeb, before and after the app's own changes. When the two cannot be merged (a full sync, for example after a note type was changed in Anki desktop), the server takes AnkiWeb's copy, adds back what the app sent since the last AnkiWeb sync (reviews, mined words, new decks and note types), and sends that to AnkiWeb. A note is only added back if the fields and card templates of its note type were not changed in Anki, a note or card deleted in Anki stays deleted, and for one changed on both sides the newer change wins, as in Anki.

## Migaku

The server can also bring your Migaku decks to the app, next to (or instead of) Anki. It signs in to Migaku with your account, keeps a copy of your Migaku collection, and answers the app at `/migaku/api/v1` with the same API as for Anki.

- **Cards:** every Migaku deck appears as `<Language>::<deck name>`, for example `French::My Cards`. Cards show the fields Migaku shows on the front and back. Japanese and Chinese readings become furigana; images come along, sound does not. Course decks show only the word and its reading: Migaku keeps the rest of a course card encrypted.
- **Due dates:** each card's due day, interval and suspended state come from Migaku, so the app shows cards as due when Migaku does.
- **Reviews:** a review in the app goes to Migaku as a Migaku review. Migaku has only pass and fail: Again counts as fail, Hard, Good and Easy as pass. The new due date is worked out with Migaku's own formula, so Migaku shows the next review where it would have put it.
- **Mined words:** with **Mined Words To** set to Migaku in the app, words you saved in matcha become cards of Migaku's Sentence type in a deck such as `Matcha::Français`, created in that language. Migaku needs to have been used once in that language.
- **Nothing is deleted in Migaku.** A card deleted in Migaku also leaves the app; the server never deletes anything in Migaku and never replaces your Migaku collection.

Add your Migaku login to `.env`:

```
MIGAKU_EMAIL='you@example.com'
MIGAKU_PASSWORD='your-migaku-password'
TZ='Europe/Berlin'
```

`TZ` should be your time zone: Migaku's day starts at 4 am local time, and the server counts days the same way.

In the app's **Flashcards Sync** settings, enter the decks in **Migaku Decks**, for example `French::My Cards`. The server address and key are the same as for Anki.

This uses Migaku's own sync protocol, which Migaku does not document; a Migaku update can break it. It signs in only with email and password (not Google or Apple sign-in).

## Reaching it from outside your home

On your home network, plain `http://` is fine. Across the internet, put the server behind HTTPS so the key is not sent in the clear, for example with [Caddy](https://caddyserver.com/) as a reverse proxy.

## Google Cloud

`deploy/gcp/startup.sh` runs the server on a Compute Engine VM, with Caddy in front for HTTPS at `<external-ip>.sslip.io`. An e2-micro VM in `us-central1`, `us-west1` or `us-east1` is in Google's free tier; Google bills a few dollars a month for its public IPv4 address.

With the [gcloud CLI](https://cloud.google.com/sdk) signed in to your project (`PROJECT` below):

```bash
gcloud services enable compute.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com --project PROJECT
gcloud artifacts repositories create matcha --repository-format=docker --location=us-central1 --project PROJECT
gcloud builds submit --tag us-central1-docker.pkg.dev/PROJECT/matcha/matcha-anki-server:latest --project PROJECT .
```

The key and the AnkiWeb login go into Secret Manager. Each command reads the value from what you type; finish with Ctrl-D:

```bash
openssl rand -hex 24 | tr -d '\n' | gcloud secrets create matcha-token --data-file=- --project PROJECT
gcloud secrets create ankiweb-username --data-file=- --project PROJECT
gcloud secrets create ankiweb-password --data-file=- --project PROJECT
```

To add or change the AnkiWeb and Migaku logins and the time zone later, run `deploy/gcp/set-logins.sh PROJECT`. It asks for each value (passwords hidden as you type), stores them in Secret Manager, and can restart the server. Migaku's day starts at 4 am local time, so set your time zone if you use the Migaku bridge (default UTC).

Let the VM's service account read them and the image:

```bash
SA=$(gcloud projects describe PROJECT --format="value(projectNumber)")-compute@developer.gserviceaccount.com
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:$SA --role=roles/artifactregistry.reader
```

Open ports 80 and 443 and create the VM:

```bash
gcloud compute firewall-rules create matcha-web --allow=tcp:80,tcp:443 --target-tags=matcha-web --project PROJECT
gcloud compute instances create matcha-anki --zone us-central1-a --machine-type e2-micro \
  --image-family debian-12 --image-project debian-cloud --boot-disk-size 30GB --boot-disk-type pd-standard \
  --scopes cloud-platform --tags matcha-web \
  --metadata matcha-image=us-central1-docker.pkg.dev/PROJECT/matcha/matcha-anki-server:latest \
  --metadata-from-file startup-script=deploy/gcp/startup.sh --project PROJECT
```

After two or three minutes the server answers at `https://<external-ip with dashes>.sslip.io`, for example `https://203-0-113-5.sslip.io/health`. Show the key for the app's settings with:

```bash
gcloud secrets versions access latest --secret=matcha-token --project PROJECT
```

To update the server, get the new version of this repository, build the image again (the `gcloud builds submit` command above) and restart the VM (`gcloud compute instances reset matcha-anki --zone us-central1-a --project PROJECT`). The collection stays on the VM's disk.

## Configuration

| Variable | Meaning |
| --- | --- |
| `MATCHA_TOKEN` | Required. The key the app sends as `Authorization: Bearer <key>`; at least 16 characters. |
| `ANKIWEB_USERNAME`, `ANKIWEB_PASSWORD` | Your AnkiWeb login. Without them, AnkiWeb sync is refused. |
| `SYNC_ENDPOINT` | Optional: your own Anki sync server instead of AnkiWeb. |
| `MIGAKU_EMAIL`, `MIGAKU_PASSWORD` | Your Migaku login, for the Migaku bridge. Without them the bridge answers but cannot sync. |
| `TZ` | Your time zone, e.g. `Europe/Berlin`: Migaku's days start at 4 am local time. |
| `DATA_DIR` | Where the collection is kept. Default `./data`; `/data` in the Docker image. |
| `PORT` | Default 8080. |
| `UPDATE_CHECK` | `off` stops the daily check for a newer release. Default on. |

## API

The app talks to the server at `/api/v1` for Anki and `/migaku/api/v1` for Migaku. It is JSON-RPC in the style of [AnkiConnect](https://git.sr.ht/~foosoft/anki-connect)'s v1 API, plus `device.*` methods made for the app. `GET /health` shows whether the server is running, its version, and a newer version if there is one.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

`python3 addon/build.py` builds the Anki add-on into `addon/dist`. It is attached to the releases of the [Flashcards app](https://github.com/eszter007/dessen-matcha-plugins/releases), with the app's version number.

## Support

The server is free. If it saved you an evening, a coffee keeps it going: [Buy me a coffee](https://buymeacoffee.com/eszter007) or [GitHub Sponsors](https://github.com/sponsors/eszter007).

## Licence

This server's own code is licensed under [CC BY-NC-SA 4.0](LICENSE): you may use, change and share it for non-commercial purposes, with credit, and changed versions must be shared under the same licence. For commercial use, ask first.

It uses the [Anki](https://github.com/ankitects/anki) library, which keeps its own licence (AGPL-3.0).
