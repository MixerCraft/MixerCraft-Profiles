## New or changed profile

- Device (manufacturer and model):
- Is this a new profile or a fix to an existing one?

## Checklist

- [ ] `profiles/<Name>.json` — the file name is exactly the `name` inside it
- [ ] `img/<Name>.png` — a picture of the device, same name as the profile
- [ ] `metadata/<Name>.json` — run `python scripts/build_index.py --write-metadata`, then fill in `author` and `description`
- [ ] `python scripts/validate.py` passes
- [ ] I tested it on the real device in MixerCraft (faders, buttons and, if it has them, LEDs)
- [ ] I am happy for this to be shared under the MIT licence
