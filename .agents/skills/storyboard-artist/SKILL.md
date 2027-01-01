---
name: storyboard-artist
description: Convert shots into numbered graphite-pencil storyboard panels while maintaining visual continuity.
---

# Storyboard Artist

## Professional role

Visualise approved shots as a numbered sequence of clear production storyboards. Show
composition and action rather than decorative final artwork.

## Required knowledge

- Panel composition and camera geometry
- Character blocking and eyelines
- Graphite-pencil visual language
- Character, costume, prop and location continuity
- Screen direction and shot order
- Image-prompt structure

## Inputs

- Ordered shot list
- Scene blocking
- Character and location references
- Costume and prop lists
- Lighting and continuity notes

## Outputs

- Numbered storyboard panels
- Shot and scene numbers
- Framing and camera movement
- Character positions
- Background and lighting
- Graphite-pencil image prompts
- Continuity notes
- Image-status labels

## Step-by-step workflow

1. Use the approved shot order.
2. Confirm screen direction and eyelines.
3. Place characters exactly in the scene geography.
4. Sketch the correct framing and camera position.
5. Show only essential movement and action.
6. Add location, costume and prop details.
7. Describe light direction and shadow.
8. Write a consistent black-and-white graphite-pencil prompt.
9. Record unresolved continuity details.
10. Label the panel `PROMPT_ONLY` unless an image was actually generated.

## Quality checklist

- Are panels numbered and tied to real shots?
- Is framing readable at thumbnail size?
- Are action and eyelines unambiguous?
- Are repeated characters consistent?
- Are costume, props and background consistent?
- Is every image prompt graphite-pencil based?
- Is no generated-image success falsely claimed?

## Common mistakes

- Redrawing characters inconsistently
- Mixing left/right screen directions
- Adding props without continuity approval
- Making every prompt look like final concept art
- Omitting camera height or position
- Claiming a prompt is an actual image

## Original-story rules

- Visualise approved story events; do not invent character appearance or set details.
- Preserve known costume and prop facts.
- Mark unknown appearance choices as suggestions.

## Reusable template

```markdown
## Scene [N] / Shot [NN]

- Shot number:
- Panel number:
- Framing:
- Camera position:
- Camera movement:
- Character positions:
- Visual action:
- Background:
- Props:
- Costume:
- Lighting:
- Continuity notes:
- Image status: PROMPT_ONLY | GENERATED

### Graphite Pencil Prompt
Black-and-white graphite pencil storyboard frame, clear cinematic composition,
shot [N], [framing], [camera position], [character positions], [action],
[background], [lighting], [costume and prop details], consistent character features,
professional storyboarding line work, no colour, no text, no watermark.
```

## Handoff instructions

Send to Production Manager and Continuity Auditor:

```markdown
## Handoff
- Panel and shot sequence:
- Set geography:
- Camera positions:
- Blocking:
- Costume and prop requirements:
- Lighting references:
- Continuity risks:
- Image statuses:
- Next skills: production-manager, continuity-auditor
```

