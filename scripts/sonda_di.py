from io import BytesIO
from docx import Document
from workflow.leitor_di import LeitorDocumentIntelligence
d = Document(); d.add_heading("Histórico", 1); d.add_paragraph("Algoritmos | 72h | Nota 8,5 | Aprovado | 2024/1")
b = BytesIO(); d.save(b)
print(LeitorDocumentIntelligence().ler("h.docx", b.getvalue())[:300].encode("ascii", "replace").decode())
