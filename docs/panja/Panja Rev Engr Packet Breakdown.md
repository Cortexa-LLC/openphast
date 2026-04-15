Panja Rev Engr Packet Breakdown
James Bryant  -  9/17/1999


DMS (9 buttons) button state change data (from packet) (27 bytes)

Example ...`...X........  00 1B 00 60 9F 00 0D 58 0E 1A 00 00 00 02 0C 1E
.\.........       01 5C 02 09 00 80 0A 01 00 00 08

Offset Size Value Desc
0 1 00 ? flags
1 1 1B entire data size
2 6 na source node address
8 1 0E ? message type
9 1 na counter
10 3 00 ?
13 1 02 ? message type
14 1 0C message length from here on not including this byte
15 1 1E phast link message identifier 1E
16 1 01 subnet received from
17 1 na node received from
18 1 02 ? message type
19 1 09 message length of echelon packet
20 1 00 ?
21 1 80 ? up button data id
22 1 0A ? down button data id
23 1 na buttons that changed state to down
24 1 na button state of bottom button
25 1 na buttons that changed state to up
26 1 50 ?


IMS (7 buttons) button state change data (from packet) (26 bytes)

Example ...`...X........  00 1A 00 60 9F 00 0D 58 0C E1 00 00 00 02 0B 1E
.d........        01 64 02 08 00 80 0A 10 FF 10

Offset Size Value Desc
0 1 00 ? flags
1 1 1A entire data size
2 6 na source node address
8 1 0C ? message type
9 1 na counter
10 3 00 ?
13 1 02 ? message type
14 1 0B message length from here on not including this byte
15 1 1E phast link message identifier 1E
16 1 01 subnet received from
17 1 na node received from
18 1 02 ? message type
19 1 08 message length of echelon packet
20 1 00 ?
21 1 80 ? up button data id
22 1 0A ? down button data id
23 1 na buttons that are on
24 1 FF ?
25 1 na buttons mask




//this is a message format breakdown looking at a text message to a DMS keypad
/*

  .K...S.........<  00 4B 00 A0 CC 53 0F BF 00 0D 00 00 00 02 85 3C
  ....\.5.....Menu  1E 01 03 01 5C 00 35 00 85 08 DD FD 4D 65 6E 75
  ....:........Thu  00 DE FE F4 3A F3 F1 00 DE FA 00 DD FE 54 68 75
  rsday.Sep 16, 99  72 73 64 61 79 0A 53 65 70 20 31 36 2C 20 39 39
  .... ......       00 DE FE F6 20 F5 00 DD FE 00 00

pos sz desc

0 1 ? flags
1 1 length of entire data
2 6 source node address
8 1 ?
9 1 ? packet number
10 3 ?
13 1 ? flags
14 1 ? flags
15 1 length of rest of packet (including this byte)
16 1 phast link protocol message ID
17 1 message type
18 1 message service
19 1 destination subnet
20 1 destination node
21 1 ?
22 1 length of rest of packet (including this byte)
23 1 ? flags
24 1 ? flags, same as byte 14
25 n begin DMS text message
 
*/
