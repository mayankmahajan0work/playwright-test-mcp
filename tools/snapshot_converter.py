import re
from typing import List, Dict, Optional
import os


class LocatorStrategy:
    """Hierarchical locator strategy for robust Playwright test generation"""
    
    def __init__(self, element_type: str, name: str = "", ref: str = "", text: str = "", context: str = ""):
        self.element_type = element_type
        self.name = name
        self.ref = ref
        self.text = text
        self.context = context
        self.locators = []
        self.needs_exact = False  # Flag for substring collision detection
        self._generate_locators()
    
    def mark_needs_exact(self):
        """Mark this element as needing exact match due to name collision"""
        self.needs_exact = True
        # Regenerate locators with exact flag
        self.locators = []
        self._generate_locators()
    
    def _generate_locators(self):
        """Generate locators in priority order"""

        # Priority 1: Semantic role with accessible name (most reliable)
        if self.element_type in ['button', 'link', 'textbox', 'checkbox', 'radio',
                                'combobox', 'heading', 'dialog', 'group'] and self.name:
            role_map = {
                'textbox': 'textbox',
                'link': 'link',
                'button': 'button',
                'checkbox': 'checkbox',
                'radio': 'radio',
                'combobox': 'combobox',
                'heading': 'heading',
                'dialog': 'dialog',
                'group': 'group'
            }
            if self.element_type in role_map:
                # Escape single quotes in name
                escaped_name = self.name.replace("'", "\\'")
                exact_param = ", exact: true" if self.needs_exact else ""
                self.locators.append({
                    'code': f"page.getByRole('{role_map[self.element_type]}', {{ name: '{escaped_name}'{exact_param} }})",
                    'priority': 1,
                    'description': f"Semantic role-based locator for {self.element_type}"
                })

        # Priority 2: Label-based locator for form fields (including combobox fallback)
        if self.element_type in ['textbox', 'combobox', 'checkbox', 'radio'] and self.name:
            escaped_name = self.name.replace("'", "\\'")
            self.locators.append({
                'code': f"page.getByLabel('{escaped_name}')",
                'priority': 2,
                'description': f"Label-based locator for form field"
            })

        # Priority 2.5: For combobox, try placeholder as fallback
        if self.element_type == 'combobox' and self.name:
            escaped_name = self.name.replace("'", "\\'")
            self.locators.append({
                'code': f"page.getByPlaceholder('{escaped_name}')",
                'priority': 2.5,
                'description': f"Placeholder-based locator for combobox"
            })

        # Priority 3: Placeholder for textbox
        if self.element_type == 'textbox' and self.name:
            escaped_name = self.name.replace("'", "\\'")
            self.locators.append({
                'code': f"page.getByPlaceholder('{escaped_name}')",
                'priority': 3,
                'description': f"Placeholder-based locator"
            })

        # Priority 4: Text content (less reliable, use for buttons/links without role)
        if self.text and len(self.text) > 1 and self.text not in ['--None--']:
            escaped_text = self.text.replace("'", "\\'")
            self.locators.append({
                'code': f"page.getByText('{escaped_text}')",
                'priority': 4,
                'description': f"Text-based locator"
            })

        # Sort by priority
        self.locators.sort(key=lambda x: x['priority'])
    
    def get_best_locator(self) -> Optional[str]:
        """Return the best available locator"""
        return self.locators[0]['code'] if self.locators else None
    
    def get_all_locators(self) -> List[Dict[str, str]]:
        """Return all locators with fallback chain"""
        return self.locators


def parse_snapshot(snapshot_text: str) -> List[LocatorStrategy]:
    """Parse snapshot and extract elements with hierarchical locator strategies"""

    strategies = []
    label_map = {}  # ref -> label text
    field_to_label = {}  # field ref -> label text (for nested/complex cases)
    last_label = None
    last_label_ref = None

    # Patterns
    pattern1 = re.compile(
        r'-\s+(button|link|textbox|checkbox|radio|combobox|heading|dialog|group|searchbox)\s+"([^"]+)".*\[ref=([^\]]+)\]',
        re.IGNORECASE
    )
    pattern2 = re.compile(
        r'-\s+(button|link|textbox|checkbox|radio|combobox|heading|dialog|group|searchbox).*\[ref=([^\]]+)\]',
        re.IGNORECASE
    )
    pattern3 = re.compile(r'-\s+text:\s*(.+)')
    pattern_label = re.compile(r'-\s+generic\s*\[ref=([^\]]+)\]:\s*([*]?[^\n]+)')
    pattern_field = re.compile(r'-\s+(textbox|combobox|checkbox|radio)\s+"([^"]+)".*\[ref=([^\]]+)\]', re.IGNORECASE)

    current_text = ""
    last_field_ref = None
    last_field_type = None
    last_field_name = None

    for line in snapshot_text.splitlines():
        original_line = line
        line = line.strip()

        # Capture label lines (generic with ref and text, e.g. *Account Name)
        match_label = pattern_label.search(line)
        if match_label:
            ref = match_label.group(1)
            label = match_label.group(2).strip()
            label_clean = label.lstrip('*').strip()
            label_map[ref] = label_clean
            last_label = label_clean
            last_label_ref = ref
            continue

        # Associate label with next field (for nested generics)
        match_field = pattern_field.search(line)
        if match_field and last_label:
            field_ref = match_field.group(3)
            # Only associate if not already mapped
            if field_ref not in field_to_label:
                field_to_label[field_ref] = last_label

        # Try pattern 1 first (with name)
        match = pattern1.search(line)
        if match:
            element_type = match.group(1).lower()
            name = match.group(2)
            ref = match.group(3)

            # If name is empty, try to find label from previous generic or field_to_label
            if not name:
                if ref in field_to_label:
                    name = field_to_label[ref]
                elif ref in label_map:
                    name = label_map[ref]
            elif name.startswith('*'):
                name = name.lstrip('*').strip()

            strategy = LocatorStrategy(
                element_type=element_type,
                name=name,
                ref=ref,
                text=current_text
            )
            if strategy.locators:
                strategies.append(strategy)
            current_text = ""
            last_field_ref = ref
            last_field_type = element_type
            last_field_name = name
            continue

        # Try pattern 2 (without name, just ref)
        match = pattern2.search(line)
        if match:
            element_type = match.group(1).lower()
            ref = match.group(2)
            name = ""
            # Try to find label from field_to_label or label_map
            if ref in field_to_label:
                name = field_to_label[ref]
            elif ref in label_map:
                name = label_map[ref]

            strategy = LocatorStrategy(
                element_type=element_type,
                name=name,
                ref=ref,
                text=current_text
            )
            if strategy.locators:
                strategies.append(strategy)
            current_text = ""
            last_field_ref = ref
            last_field_type = element_type
            last_field_name = name
            continue

        # Capture text content
        match = pattern3.search(line)
        if match:
            current_text = match.group(1).strip()

    # Post-process: For any textbox/combobox/checkbox/radio with missing name, try to find label from previous lines
    for strategy in strategies:
        if strategy.element_type in ['textbox', 'combobox', 'checkbox', 'radio'] and not strategy.name:
            # Try to find label by ref
            if strategy.ref in field_to_label:
                strategy.name = field_to_label[strategy.ref]
            elif strategy.ref in label_map:
                strategy.name = label_map[strategy.ref]

    # Detect and mark name collisions
    strategies = detect_name_collisions(strategies)
    return deduplicate_strategies(strategies)


def detect_name_collisions(strategies: List[LocatorStrategy]) -> List[LocatorStrategy]:
    """Detect when element names are substrings of other elements and mark them for exact matching"""
    
    # Group strategies by element type and role
    role_groups: Dict[tuple, List[LocatorStrategy]] = {}
    
    for strategy in strategies:
        # Only check for collisions in role-based locators
        if strategy.element_type in ['button', 'link', 'textbox', 'checkbox', 'radio', 
                                      'combobox', 'heading', 'dialog', 'group'] and strategy.name:
            key = (strategy.element_type,)
            if key not in role_groups:
                role_groups[key] = []
            role_groups[key].append(strategy)
    
    # Check each group for substring collisions
    for group in role_groups.values():
        if len(group) <= 1:
            continue
            
        # For each element, check if its name is a substring of any other element's name
        for i, strategy1 in enumerate(group):
            for j, strategy2 in enumerate(group):
                if i == j:
                    continue
                
                name1 = strategy1.name.lower()
                name2 = strategy2.name.lower()
                
                # If name1 is a substring of name2, mark name1 for exact matching
                if name1 and name2 and name1 in name2 and name1 != name2:
                    strategy1.mark_needs_exact()
    
    return strategies


def deduplicate_strategies(strategies: List[LocatorStrategy]) -> List[LocatorStrategy]:
    """Remove duplicate strategies based on best locator"""
    seen = set()
    unique = []
    
    for strategy in strategies:
        best_locator = strategy.get_best_locator()
        if best_locator and best_locator not in seen:
            seen.add(best_locator)
            unique.append(strategy)
    
    return unique


def export_locators_txt(strategies: List[LocatorStrategy]) -> str:
    """Export locators with fallback chain to text format"""
    
    lines = []
    
    for i, strategy in enumerate(strategies, 1):
        all_locators = strategy.get_all_locators()
        
        lines.append(f"// Element {i}: {strategy.element_type}" + (f" '{strategy.name}'" if strategy.name else ""))
        
        for j, loc in enumerate(all_locators):
            if j == 0:
                lines.append(f"{loc['code']}")
            else:
                lines.append(f"  // Alternative {j}: {loc['code']}")
        
        lines.append("")
    
    return "\n".join(lines)


if __name__ == "__main__":
    # Read snapshot.md
    if not os.path.exists("snapshot.md"):
        print("Error: snapshot.md not found")
        exit(1)
    
    with open("snapshot.md", "r", encoding="utf-8") as f:
        snapshot = f.read()
    
    # Extract URL from snapshot
    url_match = re.search(r'- Page URL:\s*(.+)', snapshot)
    url = url_match.group(1).strip() if url_match else "https://example.com"
    
    # Parse snapshot and create locator strategies
    strategies = parse_snapshot(snapshot)
    
    print(f"\n✓ Extracted {len(strategies)} interactive elements with locator strategies")
    
    # Export to locators.txt
    locators_txt = export_locators_txt(strategies)
    with open("locators.txt", "w", encoding="utf-8") as f:
        f.write(locators_txt)
    
    print("✓ Saved locator strategies to locators.txt")
