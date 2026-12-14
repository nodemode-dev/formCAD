# EnergyPlus version {version} ({triple})

Unmodified files of the official EnergyPlus version {version} release archive for this platform, published for FormCAD as formai-binaries release `energyplus-{release}`. FormCAD downloads this archive when someone installs EnergyPlus from its Perform panel, checks every file against the record it ships, and runs `energyplus` as a separate program. FormCAD never carries EnergyPlus in its installer and never links it.

- `energyplus` is the program; its libraries, `Energy+.idd` and `Energy+.schema.epJSON` sit beside it, and `WeatherData/` holds the sample weather files of the official release.
- `EnergyPlus-LICENSE.txt` is the EnergyPlus licence and `THIRD-PARTY-NOTICES.txt` names every part and its licence.
- The official archives this one was taken from are named with their size and SHA-256 in `energyplus-licence.json` on the release page `energyplus-{release}` of https://github.com/nodemode-dev/formai-binaries.
- Check this archive with `SHA256SUMS` from the release page.
