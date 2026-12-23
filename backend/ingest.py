"""Ingest a PDF from the command line: python ingest.py ../docs/<file>.pdf"""

import argparse

from rag import ingest_pdf

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Add a PDF to the document store.")
    parser.add_argument("pdf", help="path to the PDF file")
    args = parser.parse_args()
    print(f"Done: {ingest_pdf(args.pdf)} chunks")
