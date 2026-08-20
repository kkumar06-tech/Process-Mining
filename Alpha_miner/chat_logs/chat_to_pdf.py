#!/usr/bin/env python3
"""Convert chat log markdown files to PDF with styled user/AI sections."""

import re
from pathlib import Path
from fpdf import FPDF


class ChatPDF(FFPDF):
    def header(self):
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 10, "Chat Session Log", align="C")
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def parse_chat_log(md_content: str) -> list[dict]:
    """Parse markdown chat log into structured sections."""
    sections = []
    pattern = r"^## (User|Assistant[^#]*)$\n(.*?)(?=^## |\Z)"
    
    matches = re.finditer(pattern, md_content, re.MULTILINE | re.DOTALL)
    
    for match in matches:
        role = match.group(1).strip()
        content = match.group(2).strip()
        
        if role.startswith("Assistant"):
            assistant_type = role.split("(")[1].split(")")[0] if "(" in role else ""
            role_display = f"Assistant ({assistant_type})"
        else:
            role_display = role
        
        sections.append({
            "role": role_display,
            "content": content,
            "is_user": role == "User"
        })
    
    return sections


def extract_code_blocks(content: str) -> list[tuple[str, str]]:
    """Extract code blocks from content, returning list of (text, lang) tuples."""
    code_pattern = r"```(\w*)\n(.*?)```"
    parts = []
    last_end = 0
    
    for match in re.finditer(code_pattern, content, re.DOTALL):
        if match.start() > last_end:
            text_before = content[last_end:match.start()]
            parts.append((text_before, "text"))
        
        lang = match.group(1) or "text"
        code = match.group(2)
        parts.append((code, "code"))
        last_end = match.end()
    
    if last_end < len(content):
        parts.append((content[last_end:], "text"))
    
    return parts


def wrap_text(pdf: FPDF, text: str, max_width: float) -> list[str]:
    """Wrap text to fit within max_width."""
    lines = []
    words = text.replace("\n", " ").split()
    current_line = ""
    
    for word in words:
        test_line = f"{current_line} {word}".strip()
        if pdf.get_string_width(test_line) <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = word
    
    if current_line:
        lines.append(current_line)
    
    return lines


def add_styled_section(pdf: ChatPDF, section: dict):
    """Add a section to PDF with appropriate styling based on role."""
    is_user = section["is_user"]
    
    # Set background color based on role
    if is_user:
        pdf.set_fill_color(230, 240, 255)  # Light blue for user
    else:
        pdf.set_fill_color(240, 240, 240)  # Light gray for assistant
    
    # Role header
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(50, 50, 50)
    pdf.cell(0, 8, section["role"], ln=True)
    
    # Content area with background
    x_start = pdf.get_x()
    y_start = pdf.get_y()
    
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(0, 0, 0)
    
    margin = 10
    content_width = pdf.w - 2 * margin
    
    # Process content, handling code blocks specially
    parts = extract_code_blocks(section["content"])
    
    for text, part_type in parts:
        if not text.strip():
            continue
        
        if part_type == "code":
            # Code block styling
            pdf.ln(2)
            code_x = pdf.get_x()
            code_y = pdf.get_y()
            
            # Calculate code block height
            code_lines = text.split("\n")
            line_height = 5
            block_height = len(code_lines) * line_height + 4
            
            # Draw code block background
            pdf.set_fill_color(245, 245, 245)
            pdf.rect(code_x, code_y, content_width, block_height, style="F")
            
            # Add code text
            pdf.set_font("Courier", "", 9)
            pdf.set_text_color(40, 40, 40)
            pdf.set_x(code_x + 2)
            pdf.set_y(code_y + 2)
            
            for line in code_lines:
                # Truncate if too long
                while pdf.get_string_width(line) > content_width - 4:
                    line = line[:-1]
                pdf.cell(content_width - 4, line_height, line, ln=True)
            
            pdf.set_y(pdf.get_y() + 2)
            pdf.set_font("Helvetica", "", 10)
        else:
            # Regular text with wrapping
            pdf.set_font("Helvetica", "", 10)
            lines = wrap_text(pdf, text, content_width)
            for line in lines:
                if pdf.get_x() >= pdf.w - margin:
                    pdf.set_x(margin)
                pdf.cell(content_width, 5, line, ln=True)
    
    pdf.ln(5)


def convert_to_pdf(md_file: str, output_path: str = None):
    """Convert a markdown chat log to PDF."""
    md_path = Path(md_file)
    
    if not md_path.exists():
        raise FileNotFoundError(f"File not found: {md_file}")
    
    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Extract session info from header
    session_match = re.search(r"\*\*Session ID:\*\* (.+)", content)
    session_id = session_match.group(1) if session_match else "unknown"
    
    sections = parse_chat_log(content)
    
    if not sections:
        raise ValueError("No chat sections found in file")
    
    # Create PDF
    pdf = ChatPDF()
    pdf.add_page()
    pdf.set_margins(10, 20, 10)
    
    # Title with session info
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, f"Session: {session_id}", ln=True)
    pdf.ln(5)
    
    # Add each section
    for section in sections:
        add_styled_section(pdf, section)
        pdf.ln(3)
    
    # Save PDF
    if output_path is None:
        output_path = md_path.with_suffix(".pdf")
    
    pdf.output(str(output_path))
    print(f"PDF created: {output_path}")
    return output_path


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python chat_to_pdf.py <markdown_file> [output_pdf]")
        print("Example: python chat_to_pdf.py 001-session-log.md")
        sys.exit(1)
    
    md_file = sys.argv[1]
    output = sys.argv[2] if len(sys.argv) > 2 else None
    
    convert_to_pdf(md_file, output)
