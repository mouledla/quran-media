# Quran Media for Home Assistant

![Version](https://img.shields.io/badge/version-0.16.1-228B57)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-18BCF2)
![License](https://img.shields.io/badge/license-MIT-blue)

**Listen to the Holy Quran throughout your home.**

Quran Media brings Quran recitations to Home Assistant through a dedicated, responsive media interface. Browse reciters, discover surahs and listen on compatible smart speakers, televisions or your own device — all from one place.

Powered by the [MP3Quran API](https://www.mp3quran.net/eng/api), Quran Media works directly with existing Home Assistant media players. No Music Assistant server or additional streaming service is required.

## Features

- Browse reciters and available Quran recitations.
- Search by surah name, number, Arabic name or reciter.
- Filter results, including favourites and complete Quran recitations.
- Save favourites and revisit recently selected recitations.
- Play on compatible Home Assistant `media_player` entities.
- Listen on your current phone or browser using the **This device** option.
- Manage separate Quran playback sessions on multiple speakers.
- View active recitations, reciters and playback devices from the home screen.
- Control play, pause, stop, previous, next and volume where supported.
- Repeat a surah, repeat the available recitation or automatically advance to the next surah on supported devices.
- Use a responsive interface with Home Assistant theme support.
- Configure the integration through the Home Assistant UI.
- No automatic playback simply from opening or refreshing the interface.

## Requirements

- A working Home Assistant installation with support for custom integrations.
- Internet access to retrieve MP3Quran metadata and audio streams.
- For speaker playback, a Home Assistant media player that supports remote audio URLs.
- [HACS](https://www.hacs.xyz/) if you prefer installation through HACS.

No additional Python packages or Music Assistant installation are required. A minimum Home Assistant version has not yet been formally validated.

## Installation

### Option 1 — HACS (custom repository)

1. Open HACS in Home Assistant.
2. Open the three-dot menu and select **Custom repositories**.
3. Enter `https://github.com/mouledla/quran-media` in the repository field.
4. Select **Integration** as the category and add the repository.
5. Find **Quran Media**, open it and select **Download**.
6. Restart Home Assistant.
7. Complete the configuration steps below.

This is the custom-repository installation method; inclusion in the default HACS catalogue is not implied. If HACS reports a repository validation error, use manual installation and report the error in GitHub Issues.

### Option 2 — Manual installation

1. Download the source archive from the [Releases page](https://github.com/mouledla/quran-media/releases) and extract it.
2. Copy the `custom_components/quran_media` directory into your Home Assistant configuration directory under `custom_components/`. If using the original standalone distribution, copy its `quran_media` directory instead.
3. Ensure the final path is:

   ```text
   /config/custom_components/quran_media/manifest.json
   ```

4. Restart Home Assistant.

### Configuration

1. Open **Settings → Devices & services**.
2. Select **Add integration**.
3. Search for **Quran (MP3Quran)** and complete the setup.
4. Open **Quran** from the Home Assistant sidebar.

## Using Quran Media

1. Search for a reciter or browse the available recitations.
2. Select a surah.
3. Choose a speaker or **This device** for local audio.
4. Start playback and use the player controls to manage the session.

The interface includes Discover, Library and Player views (labels may appear in Dutch in this release). Available controls depend on the selected media player's capabilities.

## Playback architecture

```text
MP3Quran API → Quran Media → Home Assistant media_player → Speaker
                         └→ Local browser audio → This device
```

For external speakers, Quran Media sends the remote audio URL through the standard Home Assistant `media_player.play_media` action. Home Assistant and the selected device handle audio playback. A backend listener manages repeat and queue progression when the device provides reliable completion information.

## Compatibility and known limitations

- Google Cast, Sonos and other Home Assistant media players are potential outputs; compatibility depends on remote URL playback support and device-reported capabilities. Physical-device compatibility has not been exhaustively tested.
- Automatic next and repeat require reliable track identity, position and duration information. Some devices do not expose enough information to determine a natural ending safely.
- Unexpected audio interruptions may still occur because of network, upstream stream or device behaviour. Their underlying cause has not been fully established.
- Local phone playback uses browser audio. Background playback and lock-screen controls depend on the operating system and Home Assistant Companion app; native CarPlay and Android Auto support are not provided.
- Active managed queues are not restored automatically after a Home Assistant restart.
- Volume and seek availability depend on the device and browser.

## Troubleshooting

**Integration not visible:** Verify the installation path, restart Home Assistant and search for `Quran (MP3Quran)` under Add integration.

**Old interface after an update:** Restart Home Assistant, then reload the browser or Companion app. Check the version shown in the Quran Media interface.

**Audio stops unexpectedly:** Test the exact same MP3 URL on the same device using Home Assistant's standard `media_player.play_media` action. Compare the behaviour and check Home Assistant logs for `quran_media` and the relevant speaker integration.

**Repeat or next does not work:** Check whether the player exposes a valid media content ID, duration and position. Try another compatible output if those attributes are unavailable.

## Feedback and contributions

Bug reports, feature suggestions and pull requests are welcome. When reporting an issue, please include:

- Quran Media and Home Assistant versions.
- Device type and relevant media player integration.
- Steps to reproduce, expected behaviour and actual behaviour.
- Relevant, anonymised Home Assistant logs.

Do not include access tokens, passwords or private server addresses in public issues.

## Release notes — v0.16.1

- Restored playback on the current phone or browser.
- Separated local playback from external speaker sessions.
- Improved mobile player spacing so the volume controls remain accessible above navigation.
- Retained standalone playback without Music Assistant.

## Credits and license

Quran audio and metadata are provided by [MP3Quran](https://www.mp3quran.net/). Thanks to the reciters, the MP3Quran project and the [Home Assistant](https://www.home-assistant.io/) community.

Quran Media is an independent community project, not an official product of Home Assistant or MP3Quran.

The repository uses the MIT License (see [LICENSE](https://github.com/mouledla/quran-media/blob/main/LICENSE)). This license does not grant rights to third-party audio recordings, metadata or trademarks; their respective terms continue to apply.
