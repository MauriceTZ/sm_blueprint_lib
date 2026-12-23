from src.sm_blueprint_lib import *

# Create empty Blueprint
bp = Blueprint()

# Put here the path to your MIDI file, here are some examples:
file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Daft Punk - One More Time.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Super Mario Bros. Ending Fanfare.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Super Mario Bros. Castle BGM.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Super Mario Bros. Underwater.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Super Mario Bros. (Overworld Theme & MIDI).mid"
# file = r"/home/mauri/Downloads/The Andy Griffith Show Theme.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\The Andy Griffith Show Theme.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Michael Jackson - Beat It (FULL DONE).mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\tottfiy.mid" # doom
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\C418 - Sweden.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\test.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Il Vento D'oro (The Golden Wind) _Giorno's Theme_ - JoJo's Bizarre Adventures.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Theme__pink_panther.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\sade-kiss_of_life.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Sade - Kiss Of Life___WWW.MIDISFREE.COM.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\California gurls.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Katy Perry - California Gurls Feat Snoop Dogg___WWW.MIDISFREE.COM.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\E1M1.MID"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Black Sabbath - Iron Man [MIDIfind.com].mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Rick_Astley_Never_Gonna_Give_You_Up.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\FE!N - Travis Scott (fein).mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\chopin-ballade3.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Undertale_-_Megalovania.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Erika - German Folk Song.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\QueenGreatest_hits_Bohemian_Rhapsody.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Careless-Whisper.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Thomas The Tank Engine Theme (MIDI).mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\ussr.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\arabesque_1_(c)oguri.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Hungarian Dance No.5.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Hungarian-Rhapsody-Nr-2.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Waltz-Of-The-Flowers-Opus-71a.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\andante_polacca_22_(c)finley.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Toccato-&-Fugue-in-D-Minor.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\The Entertainer.mid"
# file = r"C:\Users\mauri\OneDrive\Documents\GeneralUser-GS\demo MIDIs\Chopin_Nocturne_Op9_No2.mid"
# file = r"demo_MIDIs\QueenGreatest_hits_Bohemian_Rhapsody.mid"
# file = r"demo_MIDIs\E1M1.MID"
# file = r"demo_MIDIs\C. A. Debussy - Clair De Lune (1903).mid"
# file = r"demo_MIDIs\Smashmouth_-_All_Star.mid"
# file = r"demo_MIDIs\vanessa_carltona_thousand_miles.mid"

# Call midi_converter() to make the conversion
midi_converter(bp, file,
               noblip=False, doglitchweld=True, dosustain=True, transpose=0,
               color="000000", tryImitateInstruments=True, speed=1.0,
               rebalance_volumes=True,
               color_percussion="A9831C", color_bass="1A538C", color_synth="CB0A00", color_blip="49642D",
               # Store repeated passages once (fewer Timers, toggles within 2 ticks of the plain chain)
               compress=True, compress_max_error=3)

# bp.add(t :=TotebotHead_Blip((0, 0, 0), "CC72C3", (0, 0.5, 100), xaxis=1, zaxis=-2))
# bp.add(b := Button((0, 0, 2), "CC72CE"))
# connect(b, t)
print(f"Prebuild size: {len(bp.bodies[0].childs)} parts")
# Save the creation into an existing blueprint in your lift, for example "MIDI converter output"
save_blueprint("MIDI converter output", bp)
