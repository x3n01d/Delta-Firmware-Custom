DELTA MULTIBOOT CHIRP CHANNEL DRIVER

Driver file: delta_channels_chirp.py
CHIRP manufacturer: Delta Multiboot
CHIRP model: UV-K5 Channel Programmer

SETUP
1. Fully exit CHIRP so previously loaded test drivers are removed.
2. Start CHIRP; enable Help > Enable Developer Functions.
3. Use File > Load Module and select delta_channels_chirp.py.
4. In Radio > Download From Radio select manufacturer Delta Multiboot and model
   UV-K5 Channel Programmer.
5. Download a fresh image before editing, then use Upload To Radio to write it.

The module reads and writes the active profile's 200 memory channels, names,
scan list flags, and supported per-channel options. Channel names are limited
to 10 ASCII characters. Unlock the radio first if its passcode is enabled.

A CHIRP image downloaded with the built-in Quansheng unsupported profile is a
different image type. Export those channels to CSV, download a fresh image with
the Delta Multiboot driver, then import the CSV into that image.
