  Flags:        0x80  802.3
  Status:       0x00
  Packet Length:78
  Timestamp:    19:52:12.140336 09/18/1999
802.3 Header
  Destination:  FF:FF:FF:FF:FF:FF  Ethernet Broadcast
  Source:       00:60:9F:00:0D:58
  LLC Length:   60
802.2 Logical Link Control (LLC) Header
  Dest. SAP:    0xE0  Novell Netware
  Source SAP:   0xE0  Novell Netware
  Command:      0x03  Unnumbered Information
IPX - NetWare Protocol
  Checksum:             0xFFFF
  Length:               57
  Transport Control:
    Reserved:           %0000
    Hop Count:          %0000
  Packet Type:          4  SAP
  Destination Network:  0x00000000
  Destination Node:     FF:FF:FF:FF:FF:FF  Ethernet Broadcast
  Destination Socket:   0x1111
  Source Network:       0x00000000
  Source Node:          00:60:9F:00:0D:58
  Source Socket:        0x1111
  IPX Data Area:
  ...`...X........  00 1B 00 60 9F 00 0D 58 0D D4 00 00 00 02 0C 1E
  .......d...       01 06 02 09 00 80 0B 64 00 01 FF
Frame Check Sequence:  0xF9C0BE01


MLC (1 buttons) button state change data (from packet) (27 bytes)

Offset Size Value Desc
0 1 00 ? flags
1 1 1B entire data size
2 6 na source node address
8 1 0D ? message type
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
22 1 0B ? down button data id
23 1 64 ? light intensity when pressed 0x0 - 0x64
24 1 na active buttons 0x00 or 0x01
25 1 01 button mask of available buttons
26 1 na ? counter
