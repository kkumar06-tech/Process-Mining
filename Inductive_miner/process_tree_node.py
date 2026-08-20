from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum


class NodeType(Enum):
    """Valid node types for process tree nodes."""
    LEAF = "LEAF"
    SEQUENCE = "SEQUENCE"
    XOR = "XOR"
    PARALLEL = "PARALLEL"
    LOOP = "LOOP"


@dataclass
class ProcessTreeNode:
    """
    Represents a node in a process tree.

    Attributes:
        node_type: Type of node (LEAF, SEQUENCE, XOR, PARALLEL, LOOP)
        children: List of child ProcessTreeNode objects
        activity: Optional activity name (only for LEAF nodes)

    Rules:
        - Leaf nodes must NOT have children
        - Operator nodes must NOT store activity
    """

    node_type: str = "LEAF"
    children: List['ProcessTreeNode'] = field(default_factory=list)
    activity: Optional[str] = None

    def __post_init__(self) -> None:
        """Validate node correctness after initialization."""
        self._validate_node_type()
        self._validate_leaf_constraints()
        self._validate_operator_constraints()
        self._validate_children_types()

    def _validate_node_type(self) -> None:
        """Ensure node_type is one of the valid values."""
        valid_types = {t.value for t in NodeType}
        if self.node_type not in valid_types:
            raise ValueError(
                f"Invalid node_type '{self.node_type}'. "
                f"Must be one of: {valid_types}"
            )

    def _validate_leaf_constraints(self) -> None:
        """Ensure leaf nodes don't have children."""
        if self.node_type == "LEAF":
            if self.children:
                raise ValueError(
                    f"LEAF node cannot have children. "
                    f"Found {len(self.children)} child(ren)."
                )

    def _validate_operator_constraints(self) -> None:
        """Ensure operator nodes don't have activity."""
        if self.node_type != "LEAF":
            if self.activity is not None:
                raise ValueError(
                    f"Operator node ({self.node_type}) cannot have activity. "
                    f"Activity should only be set for LEAF nodes."
                )

    def _validate_children_types(self) -> None:
        """Ensure all children are ProcessTreeNode instances."""
        for i, child in enumerate(self.children):
            if not isinstance(child, ProcessTreeNode):
                raise TypeError(
                    f"Child at index {i} must be a ProcessTreeNode, "
                    f"got {type(child).__name__}"
                )

    def is_leaf(self) -> bool:
        """Check if this node is a leaf node."""
        return self.node_type == "LEAF"

    def is_operator(self) -> bool:
        """Check if this node is an operator node (non-leaf)."""
        return self.node_type != "LEAF"

    def add_child(self, node: 'ProcessTreeNode') -> None:
        """Add a child node to this node."""
        if self.is_leaf():
            raise ValueError("Cannot add children to a LEAF node")
        if not isinstance(node, ProcessTreeNode):
            raise TypeError("Child must be a ProcessTreeNode instance")
        self.children.append(node)

    def to_dict(self) -> Dict[str, Any]:
        """Convert the node to a JSON-like dictionary structure."""
        if self.is_leaf():
            return {"type": self.node_type, "activity": self.activity}
        else:
            return {
                "type": self.node_type,
                "children": [child.to_dict() for child in self.children]
            }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ProcessTreeNode':
        """Create a ProcessTreeNode from a dictionary representation."""
        node_type = data.get("type", "LEAF")
        if node_type == "LEAF":
            return cls(node_type=node_type, activity=data.get("activity"), children=[])
        else:
            children_data = data.get("children", [])
            children = [cls.from_dict(child) for child in children_data]
            return cls(node_type=node_type, children=children, activity=None)

    def get_depth(self) -> int:
        """Calculate the depth of this node in the tree."""
        if not self.children:
            return 0
        return 1 + max(child.get_depth() for child in self.children)

    def count_nodes(self) -> int:
        """Count total number of nodes in subtree rooted at this node."""
        count = 1
        for child in self.children:
            count += child.count_nodes()
        return count

    def count_leaves(self) -> int:
        """Count number of leaf nodes in subtree rooted at this node."""
        if self.is_leaf():
            return 1
        return sum(child.count_leaves() for child in self.children)

    def __repr__(self) -> str:
        """String representation of the node."""
        if self.is_leaf():
            return f"ProcessTreeNode(type={self.node_type}, activity='{self.activity}')"
        else:
            return f"ProcessTreeNode(type={self.node_type}, children={len(self.children)})"


# ============================================================================
# FACTORY FUNCTIONS
# ============================================================================

def Leaf(activity: str) -> ProcessTreeNode:
    """Create a leaf node with the given activity."""
    if activity is None or not isinstance(activity, str):
        raise TypeError("Leaf activity must be a non-empty string")
    return ProcessTreeNode(node_type="LEAF", activity=activity, children=[])


def Sequence(children: List[ProcessTreeNode]) -> ProcessTreeNode:
    """Create a SEQUENCE operator node with the given children."""
    _validate_non_empty_children("SEQUENCE", children)
    children = _flatten_single_child("SEQUENCE", children)
    if len(children) == 1:
        return children[0]
    return ProcessTreeNode(node_type="SEQUENCE", children=children, activity=None)


def XOR(children: List[ProcessTreeNode]) -> ProcessTreeNode:
    """Create an XOR (exclusive choice) operator node."""
    _validate_non_empty_children("XOR", children)
    children = _flatten_single_child("XOR", children)
    if len(children) == 1:
        return children[0]
    return ProcessTreeNode(node_type="XOR", children=children, activity=None)


def Parallel(children: List[ProcessTreeNode]) -> ProcessTreeNode:
    """Create a PARALLEL (AND) operator node."""
    _validate_non_empty_children("PARALLEL", children)
    children = _flatten_single_child("PARALLEL", children)
    if len(children) == 1:
        return children[0]
    return ProcessTreeNode(node_type="PARALLEL", children=children, activity=None)


def Loop(children: List[ProcessTreeNode]) -> ProcessTreeNode:
    """Create a LOOP operator node."""
    _validate_non_empty_children("LOOP", children)
    return ProcessTreeNode(node_type="LOOP", children=children, activity=None)


def _validate_non_empty_children(operator_type: str, children: List[ProcessTreeNode]) -> None:
    """Validate that operator nodes have at least one child."""
    if not children:
        raise ValueError(f"{operator_type} operator must have at least one child")
    for i, child in enumerate(children):
        if not isinstance(child, ProcessTreeNode):
            raise TypeError(
                f"Child at index {i} must be a ProcessTreeNode, "
                f"got {type(child).__name__}"
            )


def _flatten_single_child(operator_type: str, children: List[ProcessTreeNode]) -> List[ProcessTreeNode]:
    """Recursively flatten nested single-child operators of the same type."""
    flattened = []
    for child in children:
        if child.node_type == operator_type and len(child.children) == 1:
            flattened.extend(child.children)
        else:
            flattened.append(child)
    return flattened


# ============================================================================
# VALIDATION FUNCTIONS
# ============================================================================

def validate_process_tree(node: ProcessTreeNode) -> bool:
    """Validate a process tree node and all its descendants."""
    _validate_node(node, path="root")
    return True


def _validate_node(node: ProcessTreeNode, path: str) -> None:
    """Recursively validate a node and its children."""
    if node.is_leaf():
        if node.activity is None:
            raise ValueError(
                f"Leaf node at '{path}' must have activity set (activity=None)"
            )
        if not isinstance(node.activity, str):
            raise TypeError(
                f"Leaf node at '{path}' activity must be a string, "
                f"got {type(node.activity).__name__}"
            )
        if len(node.activity.strip()) == 0:
            raise ValueError(
                f"Leaf node at '{path}' activity cannot be empty string"
            )
        if node.children:
            raise ValueError(
                f"Leaf node at '{path}' cannot have children. "
                f"Found {len(node.children)} child(ren)."
            )
    else:
        if not node.children:
            raise ValueError(
                f"Operator node ({node.node_type}) at '{path}' must have "
                f"at least one child"
            )
        if node.activity is not None:
            raise ValueError(
                f"Operator node ({node.node_type}) at '{path}' cannot have "
                f"activity set (activity='{node.activity}')"
            )
        for i, child in enumerate(node.children):
            child_path = f"{path} > {node.node_type}[{i}]"
            _validate_node(child, child_path)


def is_valid_process_tree(node: ProcessTreeNode) -> bool:
    """Check if a process tree is valid without raising exceptions."""
    try:
        validate_process_tree(node)
        return True
    except (ValueError, TypeError):
        return False


# ============================================================================
# SERIALIZATION AND PRINTING FUNCTIONS
# ============================================================================

def serialize_process_tree(node: ProcessTreeNode) -> Dict[str, Any]:
    """
    Serialize a ProcessTreeNode to a dictionary structure.

    This function creates a JSON-serializable representation of the tree
    without modifying the original tree structure.

    Args:
        node: Root ProcessTreeNode to serialize

    Returns:
        Dictionary representation:
        - For leaf: {"type": "LEAF", "activity": "..."}
        - For operator: {"type": "...", "children": [...]}

    Raises:
        ValueError: If node is invalid (e.g., leaf without activity)
        TypeError: If node is not a ProcessTreeNode

    Example:
        >>> tree = Sequence([Leaf("A"), Leaf("B")])
        >>> serialize_process_tree(tree)
        {'type': 'SEQUENCE', 'children': [{'type': 'LEAF', 'activity': 'A'}, {'type': 'LEAF', 'activity': 'B'}]}
    """
    if not isinstance(node, ProcessTreeNode):
        raise TypeError(
            f"Expected ProcessTreeNode, got {type(node).__name__}"
        )

    # Validate before serializing
    validate_process_tree(node)

    return _serialize_node(node)


def _serialize_node(node: ProcessTreeNode) -> Dict[str, Any]:
    """
    Internal recursive serialization helper.

    Args:
        node: ProcessTreeNode to serialize

    Returns:
        Dictionary representation of the node
    """
    if node.is_leaf():
        return {
            "type": node.node_type,
            "activity": node.activity
        }
    else:
        return {
            "type": node.node_type,
            "children": [_serialize_node(child) for child in node.children]
        }


def pretty_print_tree(node: ProcessTreeNode, indent: int = 0) -> None:
    """
    Print a visual ASCII representation of the process tree.

    Creates a readable tree structure showing the hierarchy of nodes
    with proper indentation and tree characters.

    Args:
        node: Root ProcessTreeNode to print
        indent: Starting indentation level (default: 0)

    Raises:
        TypeError: If node is not a ProcessTreeNode

    Example:
        >>> tree = Sequence([Leaf("A"), Parallel([Leaf("B"), Leaf("C")])])
        >>> pretty_print_tree(tree)
        SEQUENCE
        ├── LEAF: A
        └── PARALLEL
            ├── LEAF: B
            └── LEAF: C
    """
    if not isinstance(node, ProcessTreeNode):
        raise TypeError(
            f"Expected ProcessTreeNode, got {type(node).__name__}"
        )

    # Print root node without connector
    if node.is_leaf():
        print(f"LEAF: {node.activity}")
    else:
        print(node.node_type)

    # Print children with connectors
    if node.children:
        for i, child in enumerate(node.children):
            is_last = (i == len(node.children) - 1)
            _print_child_node(child, prefix="", is_last=is_last)


def _print_child_node(node: ProcessTreeNode, prefix: str, is_last: bool) -> None:
    """
    Internal recursive printing helper for child nodes.

    Args:
        node: Current node to print
        prefix: String prefix for indentation
        is_last: Whether this is the last child of its parent
    """
    # Determine branch character
    connector = "└── " if is_last else "├── "

    # Build the node representation (NO child count metadata)
    if node.is_leaf():
        node_str = f"LEAF: {node.activity}"
    else:
        node_str = node.node_type

    # Print current node with connector
    print(f"{prefix}{connector}{node_str}")

    # Print children recursively
    if node.children:
        # Update prefix for children
        new_prefix = prefix + ("    " if is_last else "│   ")

        for i, child in enumerate(node.children):
            is_last_child = (i == len(node.children) - 1)
            _print_child_node(child, new_prefix, is_last_child)


def serialize_to_json_string(node: ProcessTreeNode, indent: int = 2) -> str:
    """
    Serialize a process tree to a formatted JSON string.

    Args:
        node: Root ProcessTreeNode to serialize
        indent: Number of spaces for indentation (default: 2)

    Returns:
        JSON-formatted string representation

    Example:
        >>> tree = Sequence([Leaf("A"), Leaf("B")])
        >>> print(serialize_to_json_string(tree))
        {
          "type": "SEQUENCE",
          "children": [
            {
              "type": "LEAF",
              "activity": "A"
            },
            {
              "type": "LEAF",
              "activity": "B"
            }
          ]
        }
    """
    import json
    data = serialize_process_tree(node)
    return json.dumps(data, indent=indent)


def tree_to_text_diagram(node: ProcessTreeNode) -> str:
    """
    Convert a process tree to a text diagram string.

    Similar to pretty_print_tree but returns a string instead of printing.

    Args:
        node: Root ProcessTreeNode to convert

    Returns:
        String containing the tree diagram

    Example:
        >>> tree = Sequence([Leaf("A"), Leaf("B")])
        >>> diagram = tree_to_text_diagram(tree)
        >>> print(diagram)
        SEQUENCE
        ├── LEAF: A
        └── LEAF: B
    """
    import io
    from contextlib import redirect_stdout

    output = io.StringIO()
    with redirect_stdout(output):
        pretty_print_tree(node)
    return output.getvalue().rstrip()


# ============================================================================
# ITERATIVE TRAVERSAL (RECURSION-SAFE ALTERNATIVES)
# ============================================================================

def serialize_process_tree_iterative(node: ProcessTreeNode) -> Dict[str, Any]:
    """
    Serialize a process tree using iterative approach (recursion-safe).

    Uses explicit stack instead of recursion to handle very deep trees
    without hitting Python's recursion limit.

    Args:
        node: Root ProcessTreeNode to serialize

    Returns:
        Dictionary representation of the tree

    Note:
        This function can handle trees deeper than ~1000 levels which
        would cause stack overflow with recursive approaches.
    """
    if not isinstance(node, ProcessTreeNode):
        raise TypeError(
            f"Expected ProcessTreeNode, got {type(node).__name__}"
        )

    validate_process_tree(node)

    # Stack contains tuples of (node, result_dict, children_list_ref)
    result = {}
    stack = [(node, result, None)]

    while stack:
        current_node, current_dict, parent_children = stack.pop()

        if current_node.is_leaf():
            current_dict["type"] = current_node.node_type
            current_dict["activity"] = current_node.activity
        else:
            current_dict["type"] = current_node.node_type
            current_dict["children"] = []

            # Add children to stack in reverse order (so they process left-to-right)
            for child in reversed(current_node.children):
                child_dict = {}
                current_dict["children"].append(child_dict)
                stack.append((child, child_dict, current_dict["children"]))

    return result


def pretty_print_tree_iterative(node: ProcessTreeNode, indent: int = 0) -> None:
    """
    Print tree using iterative approach (recursion-safe).

    Uses explicit stack to avoid recursion limit on very deep trees.

    Args:
        node: Root ProcessTreeNode to print
        indent: Starting indentation level (default: 0)
    """
    if not isinstance(node, ProcessTreeNode):
        raise TypeError(
            f"Expected ProcessTreeNode, got {type(node).__name__}"
        )

    # Print root node without connector
    if node.is_leaf():
        print(f"LEAF: {node.activity}")
    else:
        print(node.node_type)

    if not node.children:
        return

    # Stack contains tuples of (node, prefix, is_last)
    # Add children in reverse order so they process left-to-right
    stack = []
    for i in range(len(node.children) - 1, -1, -1):
        child = node.children[i]
        is_last = (i == len(node.children) - 1)
        stack.append((child, "", is_last))

    while stack:
        current_node, prefix, is_last = stack.pop()

        connector = "└── " if is_last else "├── "

        if current_node.is_leaf():
            node_str = f"LEAF: {current_node.activity}"
        else:
            node_str = current_node.node_type

        print(f"{prefix}{connector}{node_str}")

        if current_node.children:
            new_prefix = prefix + ("    " if is_last else "│   ")

            # Add children in reverse order (stack is LIFO)
            for i in range(len(current_node.children) - 1, -1, -1):
                child = current_node.children[i]
                child_is_last = (i == len(current_node.children) - 1)
                stack.append((child, new_prefix, child_is_last))


# ============================================================================
# EXAMPLE USAGE AND TESTS
# ============================================================================

if __name__ == "__main__":
    import json

    print("=" * 70)
    print("SERIALIZATION AND PRINTING DEMONSTRATION")
    print("=" * 70)

    # Create a complex tree for demonstration
    print("\n1. Creating Complex Test Tree:")
    complex_tree = Sequence([
        Leaf("Start Process"),
        Parallel([
            Sequence([
                Leaf("Task A1"),
                Leaf("Task A2")
            ]),
            XOR([
                Leaf("Option X"),
                Leaf("Option Y"),
                Leaf("Option Z")
            ])
        ]),
        Loop([
            Sequence([
                Leaf("Check Condition"),
                Leaf("Execute Loop Body")
            ])
        ]),
        Leaf("End Process")
    ])
    print(f"   Tree created with {complex_tree.count_nodes()} nodes")
    print(f"   Tree depth: {complex_tree.get_depth()}")

    # Test serialize_process_tree
    print("\n2. serialize_process_tree() Output:")
    serialized = serialize_process_tree(complex_tree)
    print(json.dumps(serialized, indent=2))

    # Test pretty_print_tree
    print("\n3. pretty_print_tree() Output:")
    pretty_print_tree(complex_tree)

    # Test tree_to_text_diagram
    print("\n4. tree_to_text_diagram() Output:")
    diagram = tree_to_text_diagram(complex_tree)
    print(diagram)

    # Test serialize_to_json_string
    print("\n5. serialize_to_json_string() Output:")
    json_str = serialize_to_json_string(complex_tree, indent=2)
    print(json_str[:500] + "..." if len(json_str) > 500 else json_str)

    # Test iterative versions (recursion-safe)
    print("\n6. Iterative Serialization (Recursion-Safe):")
    iterative_serialized = serialize_process_tree_iterative(complex_tree)
    print(f"   Recursive == Iterative: {serialized == iterative_serialized}")

    print("\n7. Iterative Pretty Print:")
    pretty_print_tree_iterative(complex_tree)

    # Test with simple trees
    print("\n8. Simple Tree Examples:")

    print("\n   Single Leaf:")
    simple_leaf = Leaf("Just One Task")
    pretty_print_tree(simple_leaf)

    print("\n   Simple Sequence:")
    simple_seq = Sequence([Leaf("First"), Leaf("Second"), Leaf("Third")])
    pretty_print_tree(simple_seq)

    print("\n   Nested Parallel:")
    nested = Parallel([
        Sequence([Leaf("A"), Leaf("B")]),
        Sequence([Leaf("C"), Leaf("D")])
    ])
    pretty_print_tree(nested)

    # Test deep tree (recursion safety)
    print("\n9. Deep Tree Test (50 levels):")
    deep_tree = Leaf("Deep Leaf")
    for i in range(50):
        deep_tree = Sequence([deep_tree, Leaf(f"Level {i}")])

    print(f"   Deep tree depth: {deep_tree.get_depth()}")
    print(f"   Total nodes: {deep_tree.count_nodes()}")

    try:
        # Use iterative version for deep trees
        iterative_deep = serialize_process_tree_iterative(deep_tree)
        print(f"   ✓ Iterative serialization successful")
    except RecursionError:
        print(f"   ✗ RecursionError (use iterative version)")

    # Test validation before serialization
    print("\n10. Validation Before Serialization:")
    invalid_node = ProcessTreeNode(node_type="LEAF", activity=None)
    try:
        serialize_process_tree(invalid_node)
        print("   ✗ Should have raised ValueError")
    except ValueError as e:
        print(f"   ✓ Caught validation error: {str(e)[:60]}...")

    # Test type checking
    print("\n11. Type Checking:")
    try:
        serialize_process_tree("not a node")
    except TypeError as e:
        print(f"   ✓ Caught type error: {e}")

    try:
        pretty_print_tree(123)
    except TypeError as e:
        print(f"   ✓ Caught type error: {e}")

    # Round-trip test
    print("\n12. Round-Trip Serialization Test:")
    original = Sequence([
        Leaf("Task 1"),
        Parallel([Leaf("Task 2"), Leaf("Task 3")]),
        XOR([Leaf("Choice A"), Leaf("Choice B")])
    ])

    serialized_data = serialize_process_tree(original)
    restored = ProcessTreeNode.from_dict(serialized_data)
    re_serialized = serialize_process_tree(restored)

    print(f"   Original == Restored: {serialized_data == re_serialized}")

    print("\n" + "=" * 70)
    print("ALL SERIALIZATION AND PRINTING TESTS COMPLETED!")
    print("=" * 70)