Response from node init message 03 with data 04 01

Response 1  28 bytes
Offset Size Value Desc
0 1 00 ? flags
1 1 1C entire data size
2 6 na source node address
8 1 00 ? message type
9 1 na counter
10 3 00 ?
13 1 02 ? message type
14 1 05 ?
15 1 0D message length from here on not including this byte
16 1 1E phast link message identifier 1E
17 1 01 subnet received from
18 1 03 ?
19 1 01 message type
20 1 na node sent from
21 1 01 ?
22 1 07 length of entire echelon data
23 1 00 ?
24 1 05 ?
25 1 03 ?
26 1 04 ?
27 1 01 ?

Response 2  23  bytes
Offset Size Value Desc
0 1 00 ? flags
1 1 17 entire data size
2 6 na source node address
8 1 09 ? message type
9 1 na counter
10 3 00 ?
13 1 02 ? message type
14 1 08 message length from here on not including this byte
15 1 1E phast link message identifier 1E
16 1 01 subnet received from
17 1 na node sent from
18 1 07 message type
19 1 05 length of entire echelon data
20 1 na counter
21 1 05 ?
22 1 03 ?

00 1C 00 A0 CC 53 0F BF 00 06 00 00 00 02 05 0D 1E 01 03 01 64 01 07 00 05 03 04 01 
