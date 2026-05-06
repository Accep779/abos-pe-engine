"""
Systemic tools for developer-focused skills.

These tools provide the actual implementation for skills like 'frontend-developer'
that define tools like 'Read', 'Write', 'Bash' in their frontmatter.
"""
import os
import subprocess
import logging
import json
from pathlib import Path
from typing import Dict, List, Any, Optional
from .base_skill import Tool, ToolParameter, ToolType

logger = logging.getLogger(__name__)

class SystemToolHandlers:
    """Registry of handlers for systemic tools."""
    
    @staticmethod
    def read_file(path: str) -> str:
        """Read content from a file."""
        file_path = Path(path)
        if not file_path.exists():
            return json.dumps({"error": "FileNotFound", "details": f"File '{path}' not found."})
        try:
            return file_path.read_text(encoding='utf-8')
        except Exception as e:
            return json.dumps({"error": "ReadError", "details": f"Error reading file '{path}': {e}"})

    @staticmethod
    def write_file(path: str, content: str) -> str:
        """Write content to a file."""
        file_path = Path(path)
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding='utf-8')
            return json.dumps({"success": True, "message": f"Successfully wrote to '{path}'."})
        except Exception as e:
            return json.dumps({"error": "WriteError", "details": f"Error writing to file '{path}': {e}"})

    @staticmethod
    def run_bash(command: str) -> str:
        """Run a bash/powershell command."""
        try:
            # Use shell=True for complex commands
            result = subprocess.run(
                command, 
                shell=True, 
                capture_output=True, 
                text=True,
                check=False
            )
            
            if result.returncode != 0:
                return json.dumps({
                    "error": "CommandFailed",
                    "exit_code": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr
                })
            
            return json.dumps({
                "success": True,
                "stdout": result.stdout,
                "stderr": result.stderr
            })
        except Exception as e:
            return json.dumps({"error": "ExecutionError", "details": f"Error executing command: {e}"})

    @staticmethod
    def list_files(pattern: str, directory: str = ".") -> List[str]:
        """List files matching a glob pattern."""
        try:
            path = Path(directory)
            files = [str(p) for p in path.glob(pattern)]
            return json.dumps({"success": True, "files": files})
        except Exception as e:
            logger.error(f"Error globbing pattern '{pattern}': {e}")
            return json.dumps({"error": "GlobError", "details": str(e)})

    @staticmethod
    def grep_search(pattern: str, directory: str = ".", recursive: bool = True) -> List[str]:
        """Search for a pattern in files."""
        try:
            results = []
            path = Path(directory)
            files = path.rglob("*") if recursive else path.glob("*")
            for f in files:
                if f.is_file():
                    try:
                        content = f.read_text(encoding='utf-8')
                        if pattern in content:
                            results.append(str(f))
                    except:
                        continue
            return json.dumps({"success": True, "matches": results})
        except Exception as e:
            logger.error(f"Error grepping pattern '{pattern}': {e}")
            return json.dumps({"error": "GrepError", "details": str(e)})

    @staticmethod
    def edit_file(path: str, old_text: str, new_text: str) -> str:
        """Replace old_text with new_text in a file."""
        file_path = Path(path)
        if not file_path.exists():
            return json.dumps({"error": "FileNotFound", "details": f"File '{path}' not found."})
        try:
            content = file_path.read_text(encoding='utf-8')
            if old_text not in content:
                return json.dumps({"error": "TextNotFound", "details": f"Text to replace not found in '{path}'."})
            new_content = content.replace(old_text, new_text)
            file_path.write_text(new_content, encoding='utf-8')
            return json.dumps({"success": True, "message": f"Successfully updated '{path}'."})
        except Exception as e:
            return json.dumps({"error": "EditError", "details": f"Error editing file '{path}': {e}"})

    @staticmethod
    def take_note(topic: str, note: str, state_context: Optional[Dict[str, Any]] = None) -> str:
        """Write a persistent note to the agent's state memory."""
        if state_context is None:
            return json.dumps({"error": "StateError", "details": "state_context not provided to take_note tool"})
            
        # Ensure agent_notes dict exists in state
        if 'agent_notes' not in state_context:
            state_context['agent_notes'] = {}
            
        # Append note or create new topic
        if topic in state_context['agent_notes']:
            state_context['agent_notes'][topic] += f"\n- {note}"
        else:
            state_context['agent_notes'][topic] = f"- {note}"
            
        return json.dumps({"success": True, "message": f"Note saved under topic '{topic}'"})

def get_system_tools() -> List[Tool]:
    """Get the standard set of system tools."""
    return [
        Tool(
            name="Read",
            description="Read content from a file",
            parameters=[ToolParameter("path", "string", "Absolute path or relative path to file")],
            handler=SystemToolHandlers.read_file
        ),
        Tool(
            name="Write",
            description="Write content to a file",
            parameters=[
                ToolParameter("path", "string", "File path"),
                ToolParameter("content", "string", "Content to write")
            ],
            handler=SystemToolHandlers.write_file
        ),
        Tool(
            name="Bash",
            description="Execute a terminal command",
            parameters=[ToolParameter("command", "string", "Command to execute")],
            handler=SystemToolHandlers.run_bash
        ),
        Tool(
            name="Glob",
            description="Find files matching a pattern",
            parameters=[
                ToolParameter("pattern", "string", "Glob pattern (e.g. **/*.py)"),
                ToolParameter("directory", "string", "Root directory", required=False, default=".")
            ],
            handler=SystemToolHandlers.list_files
        ),
        Tool(
            name="Grep",
            description="Search for text within files",
            parameters=[
                ToolParameter("pattern", "string", "Text to search for"),
                ToolParameter("directory", "string", "Directory to search", required=False, default=".")
            ],
            handler=SystemToolHandlers.grep_search
        ),
        Tool(
            name="Edit",
            description="Edit content in a file",
            parameters=[
                ToolParameter("path", "string", "File path"),
                ToolParameter("old_text", "string", "Text to search for"),
                ToolParameter("new_text", "string", "Replacement text")
            ],
            handler=SystemToolHandlers.edit_file
        ),
        Tool(
            name="take_note",
            description="Persist an important insight, summary, or fact to long-term memory. Use this to remember things across long conversations.",
            parameters=[
                ToolParameter("topic", "string", "The category or topic of the note (e.g. 'user_preferences', 'current_blockers', 'lead_insights')"),
                ToolParameter("note", "string", "The concise note to remember")
            ],
            handler=SystemToolHandlers.take_note,
            pass_state=True
        )
    ]
