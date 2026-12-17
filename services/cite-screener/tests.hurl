POST {{host}}/v1/doi?indent=true
content-type: application/json
[
        {"id":"art1", "value": "10.1093/nar/gks1195" }
]


HTTP 200
[{
    "id": "art1",
    "value": {
        "citation_1": {
            "tag": "OK",
            "rid": "gks1195-B1",
            "label": "1",
            "doi": "10.1093/nar/gkr1202",
            "pmid": "22144687",
            "cited_title": "GenBank",
            "context": "GenBank (1) is a comprehensive public database of nucleotide sequences and supporting bibliographic and biological annotation. GenBank is built and distributed by the National Center for Biotechnology Information (NCBI), a division of the National Library of Medicine (NLM), located at the campus of the U.S. National Institutes of Health (NIH) in Bethesda, MD, USA.",
            "cited_abstract": "GenBank. GenBank® is a comprehensive database that contains publicly available nucleotide sequences for more than 250,00 formally described species. These sequences are obtained primarily through submissions from individual laboratories and batch submissions from large-scale sequencing projects, including whole-genome shotgun (WGS) and environmental sampling projects. Most submissions are made using the web-based BankIt or standalone Sequin programs, and accession numbers are assigned by GenBank staff upon receipt. Daily data exchange with the European Nucleotide Archive (ENA) and the DNA Data..."
        },
        "citation_2": {
            "tag": "OK",
            "rid": "gks1195-B2",
            "label": "2",
            "doi": "10.1093/nar/gkq967",
            "pmid": "20972220",
            "cited_title": "The European Nucleotide Archive",
            "context": "NCBI builds GenBank primarily from the submission of sequence data from authors and from the bulk submission of expressed sequence tag (EST), genome survey sequence (GSS), whole-genome shotgun (WGS) and other high-throughput data from sequencing centres. The U.S. Patent and Trademark Office also contributes sequences from issued patents. GenBank participates with the European Molecular Biology Laboratory Nucleotide Sequence Database (EMBL-Bank), part of the European Nucleotide Archive (ENA) (2), and the DNA Data Bank of Japan (DDBJ) (3) as a partner in the International Nucleotide Sequence Database Collaboration (INSDC). The INSDC partners exchange data daily to ensure that a uniform and comprehensive collection of sequence information is available worldwide. NCBI makes the GenBank data available at no cost over the Internet, through FTP and a wide range of web-based retrieval and analysis services (4).",
            "cited_abstract": "The European Nucleotide Archive. The European Nucleotide Archive (ENA; http://www.ebi.ac.uk/ena) is Europe's primary nucleotide-sequence repository. The ENA consists of three main databases: the Sequence Read Archive (SRA), the Trace Archive and EMBL-Bank. The objective of ENA is to support and promote the use of nucleotide sequencing as an experimental research platform by providing data submission, archive, search and download services. In this article, we outline these services and describe major changes and improvements introduced during 2010. These include extended EMBL-Bank and SRA-data ..."
        },
        "citation_3": {
            "tag": "OK",
            "rid": "gks1195-B3",
            "label": "3",
            "doi": "10.1093/nar/gkq1041",
            "pmid": "21062814",
            "cited_title": "DDBJ progress report",
            "context": "NCBI builds GenBank primarily from the submission of sequence data from authors and from the bulk submission of expressed sequence tag (EST), genome survey sequence (GSS), whole-genome shotgun (WGS) and other high-throughput data from sequencing centres. The U.S. Patent and Trademark Office also contributes sequences from issued patents. GenBank participates with the European Molecular Biology Laboratory Nucleotide Sequence Database (EMBL-Bank), part of the European Nucleotide Archive (ENA) (2), and the DNA Data Bank of Japan (DDBJ) (3) as a partner in the International Nucleotide Sequence Database Collaboration (INSDC). The INSDC partners exchange data daily to ensure that a uniform and comprehensive collection of sequence information is available worldwide. NCBI makes the GenBank data available at no cost over the Internet, through FTP and a wide range of web-based retrieval and analysis services (4).",
            "cited_abstract": "DDBJ progress report. The DNA Data Bank of Japan (DDBJ, http://www.ddbj.nig.ac.jp) provides a nucleotide sequence archive database and accompanying database tools for sequence submission, entry retrieval and annotation analysis. The DDBJ collected and released 3,637,446 entries/2,272,231,889 bases between July 2009 and June 2010. A highlight of the released data was archive datasets from next-generation sequencing reads of Japanese rice cultivar, Koshihikari submitted by the National Institute of Agrobiological Sciences. In this period, we started a new archive for quantitative genomics data, ..."
        },
        "citation_4": {
            "tag": "OK",
            "rid": "gks1195-B4",
            "label": "4",
            "doi": "10.1093/nar/gks1189",
            "pmid": "23193264",
            "cited_title": "Database resources at the National Center for Biotechnology Information",
            "context": "NCBI builds GenBank primarily from the submission of sequence data from authors and from the bulk submission of expressed sequence tag (EST), genome survey sequence (GSS), whole-genome shotgun (WGS) and other high-throughput data from sequencing centres. The U.S. Patent and Trademark Office also contributes sequences from issued patents. GenBank participates with the European Molecular Biology Laboratory Nucleotide Sequence Database (EMBL-Bank), part of the European Nucleotide Archive (ENA) (2), and the DNA Data Bank of Japan (DDBJ) (3) as a partner in the International Nucleotide Sequence Database Collaboration (INSDC). The INSDC partners exchange data daily to ensure that a uniform and comprehensive collection of sequence information is available worldwide. NCBI makes the GenBank data available at no cost over the Internet, through FTP and a wide range of web-based retrieval and analysis services (4).",
            "cited_abstract": "Database resources of the National Center for Biotechnology Information. In addition to maintaining the GenBank® nucleic acid sequence database, the National Center for Biotechnology Information (NCBI, http://www.ncbi.nlm.nih.gov) provides analysis and retrieval resources for the data in GenBank and other biological data made available through the NCBI web site. NCBI resources include Entrez, the Entrez Programming Utilities, MyNCBI, PubMed, PubMed Central, Gene, the NCBI Taxonomy Browser, BLAST, BLAST Link (BLink), Primer-BLAST, COBALT, Splign, RefSeq, UniGene, HomoloGene, ProtEST, dbMHC, dbS..."
        },
        "citation_5": {
            "tag": "OK",
            "rid": "gks1195-B5",
            "label": "5",
            "doi": "10.1093/nar/gkr1178",
            "pmid": "22139910",
            "cited_title": "The NCBI Taxonomy database",
            "context": "Database sequences are classified and can be queried using a comprehensive sequence-based taxonomy (www.ncbi.nlm.nih.gov/taxonomy/) developed by NCBI in collaboration with EMBL-Bank and DDBJ and with the valuable assistance of external advisers and curators (5). Almost 260 000 formally described species are represented in GenBank, and the top species in the non-WGS GenBank divisions are listed in Table 2. Table 2.Top organisms in GenBank (Release 191)OrganismNon-WGS base pairsHomo sapiens16 310 774 187Mus musculus9 974 977 889Rattus norvegicus6 521 253 272Bos taurus5 386 258 455Zea mays5 062 731 057Sus scrofa4 887 861 860Danio rerio3 120 857 462Strongylocentrotus purpuratus1 435 236 534Macaca mulatta1 256 203 101Oryza sativa Japonica Group1 255 686 573Xenopus (Silurana) tropicalis1 249 938 611Nicotiana tabacum1 197 357 811Arabidopsis thaliana1 144 226 616Drosophila melanogaster1 119 965 220Pan troglodytes1 008 323 292Vitis vinifera999 010 073Canis lupus familiaris951 238 343Glycine max906 638 854Gallus gallus899 631 338Triticum aestivum898 689 329",
            "cited_abstract": "The NCBI Taxonomy database. The NCBI Taxonomy database (http://www.ncbi.nlm.nih.gov/taxonomy) is the standard nomenclature and classification repository for the International Nucleotide Sequence Database Collaboration (INSDC), comprising the GenBank, ENA (EMBL) and DDBJ databases. It includes organism names and taxonomic lineages for each of the sequences represented in the INSDC's nucleotide and protein sequence databases. The taxonomy database is manually curated by a small group of scientists at the NCBI who use the current taxonomic literature to maintain a phylogenetic taxonomy for the so..."
        },
        "citation_6": {
            "tag": "OK",
            "rid": "gks1195-B6",
            "label": "6",
            "doi": "10.1093/nar/gkr854",
            "pmid": "22009675",
            "cited_title": "The Sequence Read Archive: explosive growth of sequencing data",
            "context": "The TSA division contains transcriptome shotgun assembly sequences that are assembled from sequences deposited in the NCBI Trace Archive, the Sequence Read Archive (SRA) and the EST division of GenBank. Although neither the Trace Archive nor SRA is a part of GenBank, they are part of the INSDC and provide access to the data underlying these assemblies (4,6). TSA records have ‘TSA’ as their keyword and can be retrieved with the query ‘tsa[properties]’. TSA continues to be one of the most rapidly growing divisions of GenBank, more than tripling in size over the past year (Table 1).",
            "cited_abstract": "The Sequence Read Archive: explosive growth of sequencing data. New generation sequencing platforms are producing data with significantly higher throughput and lower cost. A portion of this capacity is devoted to individual and community scientific projects. As these projects reach publication, raw sequencing datasets are submitted into the primary next-generation sequence data archive, the Sequence Read Archive (SRA). Archiving experimental data is the key to the progress of reproducible science. The SRA was established as a public repository for next-generation sequence data as a part of the..."
        },
        "citation_7": {
            "tag": "no_abstract",
            "rid": "gks1195-B7",
            "label": "7",
            "doi": "10.1038/ng0893-332",
            "pmid": "8401577",
            "cited_title": "dbEST—database for “expressed sequence tags”",
            "context": "ESTs continue to be a major source of data for gene expression and annotation studies, and at almost 41 billion base pairs, it remains the largest non-WGS division in GenBank. EST data are available for download from ftp.ncbi.nlm.nih.gov/repository/dbEST/ (7) as well as from the GenBank FTP site. The data in dbEST are clustered using the BLAST programs to produce the UniGene database (www.ncbi.nlm.nih.gov/unigene) of >5.8 million gene-oriented sequence clusters representing 142 organisms (4).",
            "cited_abstract": "dbEST — database for “expressed sequence tags”..."
        },
        "citation_8": {
            "tag": "no_doi",
            "rid": "gks1195-B8",
            "label": "8",
            "doi": null,
            "pmid": null,
            "cited_title": "Submitting DNA Sequences to the Databases",
            "context": "The HTG division of GenBank (www.ncbi.nlm.nih.gov/genbank/htgs/) contains unfinished large-scale genomic records, which are in transition to a finished state (8). These records are designated as belonging to Phases 0 to 3 depending on the quality of the data, with Phase 3 being the finished state. On reaching Phase 3, HTG records are moved into the appropriate organism division of GenBank.",
            "cited_abstract": ""
        },
        "citation_9": {
            "tag": "OK",
            "rid": "gks1195-B9",
            "label": "9",
            "doi": "10.1038/35055500",
            "pmid": "11217851",
            "cited_title": "Functional annotation of a full-length mouse cDNA collection",
            "context": "The HTC division of GenBank contains high-throughput cDNA sequences that are of draft quality but may contain 5′ untranslated regions (UTRs), 3′ UTRs, partial coding regions and introns. HTC sequences that are finished and of high quality are moved to the appropriate organism division of GenBank. A project generating HTC data is described in (9).",
            "cited_abstract": "Functional annotation of a full-length mouse cDNA collection. The RIKEN Mouse Gene Encyclopaedia Project, a systematic approach to determining the full coding potential of the mouse genome, involves collection and sequencing of full-length complementary DNAs and physical mapping of the corresponding genes to the mouse genome. We organized an international functional annotation meeting (FANTOM) to annotate the first 21,076 cDNAs to be analysed in this project. Here we describe the first RIKEN clone collection, which is one of the largest described for any organism. Analysis of these cDNAs exten..."
        },
        "citation_10": {
            "tag": "OK",
            "rid": "gks1195-B10",
            "label": "10",
            "doi": "10.1093/nar/gkr1163",
            "pmid": "22139929",
            "cited_title": "BioProject and BioSample databases at NCBI: facilitating capture and organization of metadata",
            "context": "The ability to identify all GenBank records submitted by a specific group or those with a particular focus, such as metagenomic surveys, is essential for the analysis of large volumes of sequence data. The use of organism or submitter names as a means to define such a set of sequences is unreliable. The BioProject database (www.ncbi.nlm.nih.gov/bioproject), developed at NCBI and subsequently adopted across the INSDC, allows submitters to register large-scale sequencing projects under a unique project identifier, enabling reliable linkage between sequencing projects and the data they produce (10). BioProject includes pointers to data from a wide variety of projects deposited in any NCBI primary data archive. Sequencing projects focus on genomes, metagenomes, transcriptomes, comparative genomics as well as on particular loci, such as 16S ribosomal RNA. A ‘DBLINK’ line appearing in GenBank flat files identifies the sequencing projects with which a GenBank sequence record is associated. In addition, sequence records may now have a link to the BioSample database (10) that provides additional information about the biological materials used in the study that produced the sequence data. Such studies include genome-wide association studies, high-throughput sequencing, microarrays and epigenomic analyses. As an example, the TSA project GAAA (see above) contains DBLINK lines that associate the GenBank sequence record with BioProject record PRJNA54005 and BioSample record SRS283232, as well as the SRA record containing the raw data, SRR401852:",
            "cited_abstract": "BioProject and BioSample databases at NCBI: facilitating capture and organization of metadata. As the volume and complexity of data sets archived at NCBI grow rapidly, so does the need to gather and organize the associated metadata. Although metadata has been collected for some archival databases, previously, there was no centralized approach at NCBI for collecting this information and using it across databases. The BioProject database was recently established to facilitate organization and classification of project data submitted to NCBI, EBI and DDBJ databases. It captures descriptive inform..."
        },
        "citation_11": {
            "tag": "OK",
            "rid": "gks1195-B11",
            "label": "11",
            "doi": "10.1093/nar/25.17.3389",
            "pmid": "9254694",
            "cited_title": "Gapped BLAST and PSI-BLAST: a new generation of protein database search programs",
            "context": "Sequence-similarity searches are the most fundamental and frequent type of analysis performed on GenBank data. NCBI offers the BLAST family of programs (blast.ncbi.nlm.nih.gov) to detect similarities between a query sequence and database sequences (11,12). BLAST searches may be performed on the NCBI website (13) or by using a set of standalone programs distributed by FTP (4). Table 3 displays the appropriate BLAST databases for the various divisions of GenBank.",
            "cited_abstract": "Gapped BLAST and PSI-BLAST: a new generation of protein database search programs. The BLAST programs are widely used tools for searching protein and DNA databases for sequence similarities. For protein comparisons, a variety of definitional, algorithmic and statistical refinements described here permits the execution time of the BLAST programs to be decreased substantially while enhancing their sensitivity to weak similarities. A new criterion for triggering the extension of word hits, combined with a new heuristic for generating gapped alignments, yields a gapped BLAST program that runs at ap..."
        },
        "citation_12": {
            "tag": "OK",
            "rid": "gks1195-B12",
            "label": "12",
            "doi": "10.1093/nar/26.17.3986",
            "pmid": "9705509",
            "cited_title": "Protein sequence similarity searches using patterns as seeds",
            "context": "Sequence-similarity searches are the most fundamental and frequent type of analysis performed on GenBank data. NCBI offers the BLAST family of programs (blast.ncbi.nlm.nih.gov) to detect similarities between a query sequence and database sequences (11,12). BLAST searches may be performed on the NCBI website (13) or by using a set of standalone programs distributed by FTP (4). Table 3 displays the appropriate BLAST databases for the various divisions of GenBank.",
            "cited_abstract": "Protein sequence similarity searches using patterns as seeds. Protein families often are characterized by conserved sequence patterns or motifs. A researcher frequently wishes to evaluate the significance of a specific pattern within a protein, or to exploit knowledge of known motifs to aid the recognition of greatly diverged but homologous family members. To assist in these efforts, the pattern-hit initiated BLAST (PHI-BLAST) program described here takes as input both a protein sequence and a pattern of interest that it contains. PHI-BLAST searches a protein database for other instances of th..."
        },
        "citation_13": {
            "tag": "OK",
            "rid": "gks1195-B13",
            "label": "13",
            "doi": "10.1093/nar/gkn201",
            "pmid": "18440982",
            "cited_title": "NCBI BLAST: a better web interface",
            "context": "Sequence-similarity searches are the most fundamental and frequent type of analysis performed on GenBank data. NCBI offers the BLAST family of programs (blast.ncbi.nlm.nih.gov) to detect similarities between a query sequence and database sequences (11,12). BLAST searches may be performed on the NCBI website (13) or by using a set of standalone programs distributed by FTP (4). Table 3 displays the appropriate BLAST databases for the various divisions of GenBank.",
            "cited_abstract": "NCBI BLAST: a better web interface. Basic Local Alignment Search Tool (BLAST) is a sequence similarity search program. The public interface of BLAST, http://www.ncbi.nlm.nih.gov/blast, at the NCBI website has recently been reengineered to improve usability and performance. Key new features include simplified search forms, improved navigation, a list of recent BLAST results, saved search strategies and a documentation directory. Here, we describe the BLAST web application's new features, explain design decisions and outline plans for future improvement...."
        }
    }
}]


POST {{host}}/v1/pdf?indent=true
Content-Type: application/pdf
[Options]
skip: {{blocked}}
file,./example.pdf;


HTTP 200
# Capture the computing token
[Captures]
fr_computing_ref: jsonpath "$[0].value"
[Asserts]
variable "fr_computing_ref" exists
