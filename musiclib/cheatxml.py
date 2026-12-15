#! python

import sys, os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import re
import itertools as IT
import io
import difflib

# 1. map gdid to sid for musiclib and song name to sid, in case data-sid not on song tr

mlfn = "musiclib.xml"
with open(mlfn, "r") as fo:
    xml = fo.read()

tree = ET.fromstring(xml)

sidforgdid = {}
sidforname = {}
nsong = 0
nmp3 = 0
nsht = 0
for song in tree.findall("song"):
    sid = song.attrib["id"]
    nam = song.attrib["name"]
    sidforname[nam] = sid

    nsong += 1
    for voice in song.findall(".//voice"):
        gdid = voice.attrib["gdid"]
        sidforgdid[gdid] = sid
        nmp3 += 1

    for sheet in song.findall(".//sheet"):
        gdid = sheet.attrib["gdid"]
        sidforgdid[gdid] = sid
        nsht += 1

if False:
    for nam in sorted(sidforname):
        print(f"{sidforname[nam]} {nam}")

    print(f"{nmp3} mp3s, {nsht} sheets for {nsong} songs.")

# resourcekey was added to musiclib without quotes around the value,
# which causes the parser to abort. We don't need it here, so just remove it.

# I discovered that I need non-greedy match after resource, added the ?
# respat = re.compile(r"&(?:amp;)?resource.*([\"'])")
# the AI response that helped me remember that technique recommended
# the use of the "negated character class, instead.
respat = re.compile(r"&(?:amp;)?resource[^\"']*([\"'])")
brpat = re.compile(r"<br>")

def reptrail(mat):
    # called for each match - returns desired replacement string,
    # which is the ' or " that ended the resource key string
    return mat.group(1)

# 2. get the xml for the current list of events and parse it
# use the file in cwd - implies we'll eventually just execute in gitpages/musiclb
# copy the current list to "before" so changes can be listed later on.
evfn = "events.xml"
with open(evfn, "r") as fo:
    xml = fo.read()
before = xml

tree = ET.fromstring(xml)

# make a dict of event dicts, indexed by event yyyymmddhhmm
eventlist = {}
for ev in tree.findall("event"):
    d = ev.attrib
    # get the dtndx, removing it from the event dict. parse into datetime.
    dtndx = d.pop('dtndx')
    dt = datetime.strptime(dtndx, "%Y%m%d%H%M")
    eventlist[dt] = d

print(f"read {len(eventlist)} events from {evfn}")

cheatsdir = "../cheats"

# 3. determine list of cheat html files to process.
#    one or more cheat files may be given on the command line.
#    othewise, a list of recent cheat files will be created
listchgd = False
if len(sys.argv) < 2:
    # no cheats given - do the last 4 weeks
    oldest = (datetime.now() - timedelta(days=28)).date()

    _, _, files = next(os.walk(cheatsdir))
    htmls = [x for x in files if x.endswith(".html")]
    chdict = {}
    for fn in htmls:
        dstr = fn.split("_")
        if len(dstr) > 1:
            dt = datetime.strptime(dstr[1][:6], "%y%m%d").date()
            chdict[dt] = fn

    cheats = []
    for d in sorted(chdict, reverse = True):
        if d < oldest:
            break
        cheats.append(chdict[d])

else:
    cheats = sys.argv[1:]

for cheat in cheats:
    if len(sys.argv) < 2:
        ch = f"{cheatsdir}/{cheat}"
    else:
        ch = cheat

    with open(ch, "r") as fo:
        html = fo.read()
        print(f"\nread {len(html)} bytes from {cheat}")

        # get venue and event time from the event title
        ttarg = '<title id="doctitle">'
        n = html.find(ttarg)
        if n < 0:
            sys.exit(f"didn't find{ttarg}?")

        n2 = html.find('</title>')
        title = html[n + len(ttarg):n2]
        where, when = title.split(" - ")
        # print(f"new event is {when} at { where}")
        newevdt = datetime.strptime(when, "%B %d, %Y %I:%M%p")

        # isolate the table body (comprised of song rows)
        n = html.find("<tbody")
        n2 = html.rfind("</tbody>")

        # parse doesn't like <br> - replace with <br/>
        tab = brpat.sub(r"<br/>", html[n:n2+8])

        # parse fails if resource key value not in quotes.
        # don't care about it - just remove it.
        # note: the ' vs " in songnames, filenames, and words
        # is not an issue, but a greedy replace here made it look to be.
        tab = respat.sub(reptrail, tab)

        # parse the table
        try:
            xml = ET.fromstring(tab)
        except Exception as e:
            lineno, column = e.position
            StringIO = io.StringIO
            mylist = list(IT.islice(StringIO(tab), lineno))
            line = mylist[-1]

            caret = '{:=>{}}'.format('^', column)
            e.msg = '{}\n{}\n{}'.format(e, line, caret)
            print(f"parse error {e} for {cheat}")
            continue

        # tr data-sid has library song id (sid)
        # tr class has "qtet" if it's a quartet song.
        songlist = []
        qtetSongs = []

        # get a list of trs with class song
        songs = [
            el for el in xml.findall(".//*[@class]") if "song" in el.get("class", "").split()
        ]

        # for each song in the cheat...
        for song in songs:
            sid = None
            gdid = None
            # best way to find sid is from the <tr data-sid>
            att = dict(song.attrib)
            if 'data-sid' in att:
                sid = att['data-sid']
                # print(f"{sid} from data-sid")
            else:
                # tr is a song row, but no data-sid. find one of the song's
                # gdid and use sid for that gdid
                anc = song.find(".//a")
                if anc is None:
                    # this song has no data-sid and no <a - get the name from
                    # the second column
                    tds = song.findall("./td")
                    # only Midnight in the library is It Came Upon The
                    # Midnight Clear - just hard-code its sid for now.
                    nam = tds[1].text.strip()
                    if "Midnight" in nam:
                        sid = "1231"
                        gdid = "???"
                        # print(f"{sid} {nam} from hardcoded")
                    else:
                        sys.exit(f"no gdid found for {nam}")
                else:
                    # the href has the gdid of the mp3 or sheet.
                    # isolate it, and get the corresponding sid.
                    href = anc.attrib["href"]
                    n = href.find("id=")
                    if n < 0:
                        sys.exit("didn't find id= in {href}?")
                    gdid = href[n+3:]
                    sid = sidforgdid[gdid]
                    nam = anc.text

                    # print(f"{sid} {nam}")

            if sid is None:
                sys.exit(f"sid is None for {gdid}")
            else:
                songlist.append(sid)

            qtet = 'qtet' in att['class']
            if qtet:
                qtetSongs.append(sid)

        songlist = ' '.join(songlist)
        qtetSongs = ' '.join(qtetSongs)

        # print(songlist)

        event = {'when': when, 'where':where, 'songlist':songlist, 'qtetSongs':qtetSongs}
        # add cheat to event list. this will replace an existing event
        # at the same date/time.

        if newevdt in eventlist and event == eventlist[newevdt]:
            # print(f"ignoring cheat for existing event on {newevdt:%b %d, %Y}")
            pass
        elif newevdt in eventlist:
            # event has changed...
            # print(f"replacing event def for {newevdt:%b %d, %Y}")
            eventlist[newevdt] = event
            listchgd = True
        else:
            eventlist[newevdt] = event
            listchgd = True

if listchgd:
    # re-create the xml file. rename the old one for backup,
    # at least until we gain some confidence in this new approach.
    backup = f"{evfn}~"
    os.replace(evfn, backup)

    with open(evfn, "w") as fo:
        fo.write('''<?xml version="1.0" encoding="utf-8"?>
<?xml-stylesheet type="text/xsl" href="eventlist.xsl"?>
<eventlist name="Tuners Event List">
''')
        for dt in sorted(eventlist, reverse=True):
            ev = eventlist[dt]
            dtndx = f"{dt:%Y%m%d%H%M}"
            ev['dtndx'] = dtndx
            if 'qtetSongs' in ev:
                fo.write('  <event where="{where}" when="{when}" dtndx="{dtndx}" songlist="{songlist}" qtetSongs="{qtetSongs}" />\n'.format(**ev))
            else:
                fo.write('  <event where="{where}" when="{when}" dtndx="{dtndx}" songlist="{songlist}" />\n'.format(**ev))

        fo.write("</eventlist>\n")
        fo.close()
        print(f"wrote {len(eventlist)} events to {evfn}")

# read the newly created events.xml back in, compare it to the old one.
with open(evfn, "r") as fo:
    after = fo.read()
    diff = difflib.ndiff(before.splitlines(), after.splitlines())

    lineno = 0
    hdrout = False
    # diff lines have a + on col. 1 for new version of a changed line,
    # a - for the old version, a ? for a line showing where the difference is,
    # or a space for unchanged lines.
    for lin in diff:
        lineno += 1
        if lin[0] != " ":
            if not hdrout:
                print(f"\nat line {lineno}:")
                hdrout = True
            print(lin)
        else:
            hdrout = False
