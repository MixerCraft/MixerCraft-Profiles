# MixerCraft Profiles

The official community library of MixerCraft device profiles for MIDI controllers and control surfaces.

> [!NOTE]
> This repository is a draft and is still being built. Profiles and file formats may change.

A profile tells MixerCraft what the faders, knobs, buttons and LEDs on a controller are, and arranges them into mixer groups. Each profile here comes with a picture of the device and a metadata file.

## Using a profile

1. Find your device in the [`profiles`](profiles) folder and open its file.
2. Select **Download raw file** on GitHub.
3. In MixerCraft, go to **Profiles › Import** and choose the file, or drop it on the MixerCraft window.

## Repository structure

| Path | Contents |
|---|---|
| `profiles/` | MixerCraft profiles, one JSON file per device |
| `img/` | One picture per device |
| `metadata/` | Manufacturer, model, author, description, version and tags for each profile |
| `scripts/` | Validation, metadata and gallery tools |
| `.github/` | Pull request template and GitHub Actions workflows |

The files for a device share the same name: `profiles/Akai LPD8.json`, `img/Akai LPD8.png` and `metadata/Akai LPD8.json`.

## Contributing

New profiles and fixes are welcome. You need Python 3.8 or later to run the scripts; there is nothing else to install.

1. Fork the repository and create a branch.
2. Add your profile as `profiles/<Name>.json`. The file name must exactly match the `name` inside the file, and `preset` should be `true`.
3. Add a picture as `img/<Name>.png`. 500×500 to 1000×1000 pixels works best, and it should be under 2 MB.
4. Generate the metadata file:

   ```sh
   python scripts/build_index.py --write-metadata
   ```

5. Open `metadata/<Name>.json`, check the manufacturer and model, and fill in `author` and `description`. The author is set to `MixerCraft` if you leave it.
6. Check everything:

   ```sh
   python scripts/validate.py
   python scripts/build_index.py --check-metadata
   ```

7. Test the profile on the real device in MixerCraft, including faders, buttons and any LEDs.
8. Open a pull request and complete the checklist.

The same checks run automatically on pull requests that change profiles, images, metadata or scripts.

When you change an existing profile, update its `version` and `description` by hand. The metadata script keeps values that are already there.

## Building the gallery

The scripts can also build a searchable web gallery and an `index.json` that lists every profile with its metadata and SHA-256 checksum:

```sh
python scripts/build_index.py --out site
```

Open `site/index.html` to view it. Don't commit the `site` folder.

## License

This repository is licensed under the [MIT License](LICENSE).

By submitting profiles, metadata, images, or other content to this repository, contributors agree that their contributions will be licensed under the same MIT License and may be redistributed as part of MixerCraft and related projects.
