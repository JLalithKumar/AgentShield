import { useEffect, useRef } from 'react';
import Icon from '../Icon';

export default function DetailDrawer({ title, onClose, children }) {
  const dialog = useRef(null);
  useEffect(() => {
    const node = dialog.current;
    const trigger = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, []);

  return (
    <dialog className="detail-drawer" ref={dialog} aria-label={title} onCancel={event => { event.preventDefault(); onClose(); }}
      onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="detail-drawer-content">
        <button type="button" className="secondary drawer-close" aria-label="Close scenario details" onClick={onClose}><Icon name="close" size={18} /></button>
        {children}
      </div>
    </dialog>
  );
}
