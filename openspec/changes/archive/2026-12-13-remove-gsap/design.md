# Design

## Context

The workflow shell and the onboarding dialog use GSAP to fade and slide elements. During a workflow transition, Review can start to save or lose export readiness while the current step is fading out. Navigation must still check that state at the point where it switches the view.

## Goals / Non-Goals

**Goals:** Preserve transition timings, direction, focus handling and reduced motion. Cancel superseded animations and animations owned by unmounted components.

**Non-Goals:** Redesign the screens or change workflow state, onboarding content or persistence.

## Decisions

- Use the Web Animations API to animate opacity and transform. Its finish event lets React swap content between the exit and entry animations. Keep the existing reduced motion guard for an immediate swap.
- Share the animation for a sliding content swap. The workflow shell still owns navigation and focus, and the onboarding dialog still owns dismissal and focus trapping.
- Keep an explicit cancellation function for each content swap. Cancel it when repeating an action or unmounting so a stale callback cannot swap the content later.

## Risks / Trade-offs

- Animation can defer focus and navigation. Verify the transition with keyboard input and verify the immediate path with reduced motion.
- Repeated actions can start competing animations. Verify rapid Next followed by Escape and check that the dialog can be reopened cleanly.
