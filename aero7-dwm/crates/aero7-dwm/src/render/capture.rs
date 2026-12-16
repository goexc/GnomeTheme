//! Track C2 — On-demand lossless GPU RGBA frame readback for `xdg-desktop-portal-aero7`
//! (`Screenshot` & `PickColor`). Zero per-frame cost when idle!

use anyhow::{Context, Result};
use smithay::{
    backend::{
        allocator::Fourcc,
        renderer::{
            Bind, ExportMem, Frame, Offscreen, Renderer, TextureMapping,
            element::{Element, RenderElement},
            gles::GlesRenderer,
        },
    },
    utils::{Buffer as BufferCoord, Logical, Physical, Rectangle, Scale, Size, Transform},
};

use crate::render::AeroRenderElements;

/// Render the current compositor element list into an offscreen `Abgr8888` GPU texture and read
/// back linear tightly-packed RGBA8888 bytes (`width * height * 4`) via `ExportMem::copy_texture`.
pub fn capture_elements_to_rgba(
    renderer: &mut GlesRenderer,
    elements: &[AeroRenderElements],
    out_size: Size<i32, Logical>,
    scale: f64,
) -> Result<(i32, i32, Vec<u8>)> {
    let phys: Size<i32, Physical> = out_size.to_physical_precise_round(scale);
    let w = phys.w.max(1);
    let h = phys.h.max(1);
    let buf_sz: Size<i32, BufferCoord> = Size::from((w, h));
    let mut offscreen = renderer
        .create_buffer(Fourcc::Abgr8888, buf_sz)
        .context("portal capture create_buffer failed")?;

    let damage = [Rectangle::from_size(phys)];
    let scale_f = Scale::from(scale);
    {
        let mut fb = renderer
            .bind(&mut offscreen)
            .context("portal capture bind failed")?;
        let mut frame = renderer
            .render(&mut fb, phys, Transform::Normal)
            .context("portal capture render failed")?;
        let _ = frame.clear([0.05, 0.14, 0.28, 1.0].into(), &damage);
        for el in elements.iter().rev() {
            let src = el.src();
            let dst = el.geometry(scale_f);
            let _ = el.draw(&mut frame, src, dst, &damage, &[]);
        }
        let _ = frame.finish().context("portal capture frame finish failed")?;
    }

    let region: Rectangle<i32, BufferCoord> = Rectangle::from_size(buf_sz);
    let mapping = renderer
        .copy_texture(&offscreen, region, Fourcc::Abgr8888)
        .context("portal capture ExportMem::copy_texture failed")?;
    let bytes = renderer
        .map_texture(&mapping)
        .context("portal capture map_texture failed")?;

    // OpenGL FBO textures store row 0 at the bottom edge (Y-up); when `mapping.flipped()` is false,
    // `ExportMem::copy_texture` returns bottom-up rows, so invert Y to produce standard top-down RGBA.
    let expected = (w as usize) * (h as usize) * 4;
    let mut rgba = Vec::with_capacity(expected);
    if !mapping.flipped() {
        let row_bytes = (w as usize) * 4;
        for y in (0..(h as usize)).rev() {
            let start = y * row_bytes;
            if start + row_bytes <= bytes.len() {
                rgba.extend_from_slice(&bytes[start..start + row_bytes]);
            }
        }
    } else if bytes.len() >= expected {
        rgba.extend_from_slice(&bytes[..expected]);
    } else {
        rgba.extend_from_slice(bytes);
        rgba.resize(expected, 255);
    }
    Ok((w, h, rgba))
}
